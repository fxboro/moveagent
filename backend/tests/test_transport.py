"""Opt-in real HTTP SDK checks against the saved local Postman simulation."""
import os
from urllib.parse import urlsplit
import pytest
import httpx
from openai import OpenAI, InternalServerError
from sqlalchemy import select
from backend.database import SessionLocal, Base, engine
from backend.models import Candidate, ResearchRun, ToolExecution
from backend.agent_loop import run_loop
from backend.research_tools import ResearchTools
from backend.schemas import VerificationReport
from backend.model_gateway import GatewayError

URL = os.getenv('MOVEAGENT_SIMULATION_URL', '')
pytestmark = pytest.mark.skipif(not URL, reason='Start the saved Postman simulation and set MOVEAGENT_SIMULATION_URL')


def setup_run():
    assert urlsplit(URL).hostname in ('localhost', '127.0.0.1'), 'Only local simulation allowed'
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        candidate = Candidate(name='HTTP Synthetic', raw_cv_text='Synthetic qualification profile for transport testing.', language_level='B1', mode='live')
        db.add(candidate)
        db.flush()
        run = ResearchRun(candidate_id=candidate.id)
        db.add(run)
        db.commit()
        return run.id


def test_real_sdk_multistep_http_loop():
    rid = setup_run()
    with OpenAI(api_key='simulation-not-a-key', base_url=URL, timeout=5, max_retries=0,
                http_client=httpx.Client(follow_redirects=False)) as client:
        result = run_loop(rid, 'verify', 'Exercise local transport', {}, VerificationReport,
                          ResearchTools(rid, {}), ('request_human_review',), client)
    assert result.limitations == ['Synthetic HTTP transport fixture']
    with SessionLocal() as db:
        run = db.get(ResearchRun, rid)
        assert run.steps == 2 and run.tokens == 300
        receipt = db.scalar(select(ToolExecution).where(ToolExecution.run_id == rid))
        assert receipt.name == 'request_human_review'
        assert 'qualification' in receipt.result


def test_real_sdk_provider_error_retains_budget():
    rid = setup_run()
    with OpenAI(api_key='simulation-not-a-key', base_url=URL, timeout=5, max_retries=0,
                http_client=httpx.Client(follow_redirects=False),
                default_headers={'X-Mock-Error': 'true'}) as client:
        with pytest.raises(GatewayError) as error:
            run_loop(rid, 'verify', 'Exercise local failure', {}, VerificationReport,
                     ResearchTools(rid, {}), ('request_human_review',), client)
        assert isinstance(error.value.__cause__, InternalServerError)
    with SessionLocal() as db:
        run = db.get(ResearchRun, rid)
        assert run.steps == 1 and run.tokens > 0
    with OpenAI(api_key='simulation-not-a-key', base_url=URL, timeout=5, max_retries=0,
                http_client=httpx.Client(follow_redirects=False)) as client:
        result = run_loop(rid, 'verify', 'Exercise local failure', {}, VerificationReport,
                          ResearchTools(rid, {}), ('request_human_review',), client)
    assert result.limitations == ['Synthetic HTTP transport fixture']
