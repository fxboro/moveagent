"""Read-only research capabilities with provenance, bounded IO and an explicit source policy."""
import hashlib
import ipaddress
import json
import os
import socket
import time
from io import BytesIO
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from lxml import html
from pydantic import Field
from pypdf import PdfReader
from sqlalchemy import select
from .database import SessionLocal
from .models import SourceDocument, Evidence
from .schemas import StrictModel
from .case_memory import quote_match_source

DEFAULT_DOMAINS = ('make-it-in-germany.com', 'arbeitsagentur.de', 'anabin.kmk.org',
    'zab.kmk.org', 'bamf.de', 'auswaertiges-amt.de', 'daad.de', 'hochschulkompass.de',
    'rwth-aachen.de', 'tum.de', 'tu.berlin', 'uni-bonn.de', 'uni-hamburg.de',
    'tu-dresden.de', 'uni-stuttgart.de', 'kit.edu', 'uni-koeln.de', 'uni-potsdam.de',
    'uni-assist.de', 'bibb.de', 'anerkennung-in-deutschland.de', 'gesetze-im-internet.de')
MAX_BYTES = 5_000_000
MAX_TEXT = 40000


def allowed_domains():
    return tuple(dict.fromkeys(DEFAULT_DOMAINS + tuple(d.strip().lower() for d in
        os.getenv('RESEARCH_ALLOWED_DOMAINS', '').split(',') if d.strip())))


def source_url(url, resolve=True):
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Only HTTPS sources on port 443 without credentials are allowed')
    if not any(host == d or host.endswith('.' + d) for d in allowed_domains()):
        raise ValueError('Source domain is not in the operator-managed allowlist')
    if resolve:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Private, local and reserved network destinations are forbidden')
    return urlunsplit(('https', parts.netloc.lower(), parts.path or '/', parts.query, ''))


def download(url):
    # Redirects are checked individually; no inherited proxy or authentication.
    deadline = time.monotonic() + 20
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
        for _ in range(4):
            url = source_url(url, resolve=False)
            host = urlsplit(url).hostname
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
                raise ValueError('Private, local and reserved network destinations are forbidden')
            address = addresses[0][4][0]
            # Pin the validated address; TLS still authenticates the original host.
            pinned = httpx.URL(url).copy_with(host=address)
            with client.stream('GET', pinned, headers={'User-Agent': 'MoveAgentResearch/2.0', 'Host': host},
                               extensions={'sni_hostname': host}) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.headers.get('location', ''))
                    continue
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise ValueError('Source retrieval exceeded time limit')
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise ValueError('Document exceeds 5 MB limit')
                return url, response.headers.get('content-type', ''), bytes(body)
    raise ValueError('Too many redirects')


def extract_bytes(data, mime):
    if 'pdf' in mime or data.startswith(b'%PDF'):
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted or len(reader.pages) > 40:
            raise ValueError('Only unencrypted PDFs up to 40 pages are supported')
        text = '\n'.join((p.extract_text() or '')[:10000] for p in reader.pages)[:MAX_TEXT]
        if len(text.strip()) < 50:
            raise ValueError('PDF has no usable text; OCR or human review required')
        return 'Official source PDF', text, []
    if not any(t in mime for t in ('html', 'text/plain')):
        raise ValueError('Unsupported source content type')
    root = html.fromstring(data)
    for element in root.xpath('//script|//style|//noscript|//iframe|//form'):
        element.drop_tree()
    title = ' '.join(root.xpath('//title/text()'))[:300] or 'Official source'
    text = ' '.join(root.text_content().split())[:MAX_TEXT]
    links = [{'title': ' '.join(a.text_content().split())[:150], 'url': a.get('href')}
             for a in root.xpath('//a[@href]')[:150]]
    return title, text, links


class SearchArgs(StrictModel):
    query: str = Field(min_length=3, max_length=400, description='Generic research terms only; never name, contact details or raw CV.')

class FetchArgs(StrictModel):
    url: str = Field(max_length=2000)

class EvidenceArgs(StrictModel):
    document_id: int
    claim: str = Field(min_length=10, max_length=1500)
    excerpt: str = Field(min_length=30, max_length=3000, description='Exact contiguous excerpt from retrieved document')

class ReadEvidenceArgs(StrictModel):
    evidence_id: int

class HumanArgs(StrictModel):
    question: str = Field(min_length=5, max_length=1000)

class CompareArgs(StrictModel):
    evidence_id: int
    candidate_quote: str = Field(max_length=1500)


TOOL_SCHEMAS = {'search_web': SearchArgs, 'fetch_page': FetchArgs, 'browse_page': FetchArgs,
                'extract_document': FetchArgs, 'save_evidence': EvidenceArgs,
                'read_evidence': ReadEvidenceArgs, 'compare_requirements': CompareArgs,
                'request_human_review': HumanArgs}
DESCRIPTIONS = {
    'search_web': 'Search for official programme, training, employment or immigration sources. Results are discovery only, not evidence.',
    'fetch_page': 'Retrieve an allowlisted official HTML/text/PDF source and discover links; no login or submission.',
    'browse_page': 'Render an allowlisted page with isolated Chromium for JavaScript content; read-only navigation, no arbitrary code or form actions.',
    'extract_document': 'Extract text from an official PDF (max 5 MB, 40 pages). Scanned documents require human review.',
    'save_evidence': 'Persist an exact source excerpt supporting a specific claim; must reference a document from this run.',
    'read_evidence': 'Retrieve an evidence record and provenance from this run.',
    'compare_requirements': 'Check an exact CV quote against cited requirement text. This does not decide eligibility or qualification equivalence.',
    'request_human_review': 'Record an unresolved question for the operator. Does not approve any action.',
}


class ResearchTools:
    def __init__(self, run_id, profile, fact_sources=None):
        self.run_id = run_id
        self.profile = profile
        self.fact_sources = fact_sources or []

    def execute(self, name, arguments):
        from .assignment_scope import CURRENT_ASSIGNMENT
        scope = CURRENT_ASSIGNMENT.get()
        if scope is not None:
            from .models import DepartmentAssignment
            from .departments import REGISTRY
            with SessionLocal() as db:
                assignment = db.get(DepartmentAssignment, scope[0])
                if self.run_id != assignment.assessment_id or name not in REGISTRY[assignment.department_id]['allowed_tools']:
                    raise ValueError('Tool exceeds this department assignment permission')
        args = TOOL_SCHEMAS[name].model_validate(arguments).model_dump()
        return getattr(self, name)(**args)

    def search_web(self, query):
        # Do not send personally identifying strings to the search provider.
        import re
        name_parts = self.profile.get('name', '').lower().split()
        if any(len(part) > 2 and re.search(r'\b' + re.escape(part) + r'\b', query.lower()) for part in name_parts) or '@' in query or re.search(r'\d{7,}', query):
            raise ValueError('Search must contain only generic research terms, no candidate identifiers')
        key = os.getenv('BRAVE_SEARCH_API_KEY')
        if not key:
            return {'error': 'BRAVE_SEARCH_API_KEY is not configured. Navigate known official sources with fetch_page instead.', 'source_domains': allowed_domains()}
        with httpx.Client(timeout=15, trust_env=False) as client:
            response = client.get('https://api.search.brave.com/res/v1/web/search',
                headers={'X-Subscription-Token': key, 'Accept': 'application/json'},
                params={'q': query, 'count': 10})
            response.raise_for_status()
        results = []
        for item in response.json().get('web', {}).get('results', []):
            try:
                url = source_url(item['url'], resolve=False)
            except (ValueError, KeyError):
                continue
            results.append({'title': item.get('title', '')[:300], 'url': url, 'snippet': item.get('description', '')[:1000]})
        return {'results': results, 'note': 'Snippets are not evidence. Fetch the source before saving an excerpt.'}

    def store_document(self, url, title, text, links, method):
        if len(text.strip()) < 50:
            raise ValueError('Page has insufficient readable text; try browse_page or request review')
        digest = hashlib.sha256(text.encode()).hexdigest()
        with SessionLocal() as db:
            document = db.scalar(select(SourceDocument).where(SourceDocument.run_id == self.run_id,
                SourceDocument.url == url, SourceDocument.content_hash == digest))
            if not document:
                document = SourceDocument(run_id=self.run_id, url=url, title=title, content=text,
                    content_hash=digest, method=method)
                db.add(document)
                db.commit()
            safe_links = []
            for link in links:
                try:
                    safe_links.append({**link, 'url': source_url(urljoin(url, link['url']), resolve=False)})
                except (ValueError, TypeError):
                    pass
            return {'document_id': document.id, 'url': url, 'retrieved_at': document.retrieved_at,
                    'title': title, 'text': text, 'links': safe_links[:35], 'untrusted_source_content': True}

    def fetch_page(self, url):
        final_url, mime, body = download(url)
        title, text, links = extract_bytes(body, mime)
        return self.store_document(final_url, title, text, links, 'http')

    def extract_document(self, url):
        return self.fetch_page(url)

    def browse_page(self, url):
        from playwright.sync_api import sync_playwright
        source_url(url)
        # Fulfil ALL browser requests via the same restricted downloader. No direct
        # network, forms, service workers, websockets or inherited browser session.
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel=os.getenv('RESEARCH_BROWSER_CHANNEL') or None,
                args=['--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
            try:
                context = browser.new_context(service_workers='block', accept_downloads=False)
                context.route_web_socket('**/*', lambda ws: ws.close())
                request_count = 0
                deadline = time.monotonic() + 35
                def route_request(route):
                    nonlocal request_count
                    request_count += 1
                    if time.monotonic() > deadline or request_count > 35 or route.request.method != 'GET' or route.request.resource_type not in ('document', 'script', 'stylesheet', 'fetch', 'xhr'):
                        return route.abort()
                    try:
                        target, mime, body = download(route.request.url)
                        if target != source_url(route.request.url, resolve=False):
                            # Preserve redirect origin semantics; browser re-enters policy.
                            return route.fulfill(status=302, headers={'location': target})
                        route.fulfill(status=200, content_type=mime, body=body)
                    except Exception:
                        route.abort()
                context.route('**/*', route_request)
                page = context.new_page()
                page.set_default_timeout(12000)
                page.goto(url, wait_until='domcontentloaded', timeout=25000)
                page.locator('body').wait_for()
                try:
                    page.wait_for_load_state('networkidle', timeout=3000)
                except Exception:
                    pass
                title, text, links = extract_bytes(page.content().encode(), 'text/html')
                return self.store_document(source_url(page.url), title, text, links, 'browser')
            finally:
                browser.close()

    def save_evidence(self, document_id, claim, excerpt):
        with SessionLocal() as db:
            doc = db.get(SourceDocument, document_id)
            if not doc or doc.run_id != self.run_id:
                raise ValueError('Document does not belong to this research run')
            if excerpt not in doc.content:
                raise ValueError('Evidence excerpt must occur verbatim in retrieved text')
            existing = db.scalar(select(Evidence).where(Evidence.run_id == self.run_id,
                Evidence.document_id == document_id, Evidence.claim == claim, Evidence.excerpt == excerpt))
            if not existing:
                existing = Evidence(run_id=self.run_id, document_id=document_id, claim=claim, excerpt=excerpt)
                db.add(existing)
                db.commit()
            return {'evidence_id': existing.id, 'url': doc.url, 'excerpt': excerpt,
                    'retrieved_at': doc.retrieved_at, 'note': 'Recorded source excerpt; semantic support still requires verification.'}

    def read_evidence(self, evidence_id):
        with SessionLocal() as db:
            from .assignment_scope import CURRENT_ASSIGNMENT
            scope = CURRENT_ASSIGNMENT.get()
            if scope is not None:
                from .models import DepartmentAssignment
                assignment = db.get(DepartmentAssignment, scope[0])
                if assignment.department_id == 'quality_assurance' and evidence_id not in json.loads(assignment.evidence_ids):
                    raise ValueError('Evidence is outside the permitted assignment references')
            evidence = db.get(Evidence, evidence_id)
            if not evidence or evidence.run_id != self.run_id:
                raise ValueError('Evidence does not belong to this research run')
            doc = db.get(SourceDocument, evidence.document_id)
            return {'id': evidence.id, 'claim': evidence.claim, 'excerpt': evidence.excerpt,
                    'url': doc.url, 'retrieved_at': doc.retrieved_at, 'content_hash': doc.content_hash}

    def compare_requirements(self, evidence_id, candidate_quote):
        evidence = self.read_evidence(evidence_id)
        matched_from = None
        if candidate_quote:
            matched_from = quote_match_source(candidate_quote, self.profile.get('cv', ''), self.fact_sources)
            if not matched_from:
                raise ValueError('Candidate fact must be an exact CV or authorized versioned fact excerpt')
        return {'requirement': evidence, 'candidate_fact': candidate_quote or None,
                'matched_from': matched_from,
                'eligibility': 'undetermined', 'note': 'Compare meaning, units and missing facts; an exact quote does not prove equivalence.'}

    def request_human_review(self, question):
        return {'requires_human_review': True, 'question': question}
