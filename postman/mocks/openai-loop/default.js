const http = require('http');
http.createServer((req, res) => {
  const reply = (status, body) => { res.writeHead(status, {'Content-Type':'application/json'}); res.end(JSON.stringify(body)); };
  if (req.method !== 'POST' || req.url !== '/v1/chat/completions') return reply(501, {error:{message:'Endpoint not modelled'}});
  if (req.headers['x-mock-error']) return reply(500, {error:{message:'Synthetic upstream outage',type:'server_error'}});
  let raw = '';
  req.on('data', chunk => raw += chunk);
  req.on('end', () => {
    try {
      const body = JSON.parse(raw);
      if (body.model !== 'gpt-4o' || !Array.isArray(body.tools) || body.parallel_tool_calls !== false) return reply(400, {error:{message:'Invalid test request'}});
      const done = body.messages.some(m => m.role === 'tool');
      const name = done ? 'finish_stage' : 'request_human_review';
      const args = done ? {reviews:[],limitations:['Synthetic HTTP transport fixture']} : {question:'Confirm the missing qualification documents.'};
      reply(200, {id:'chatcmpl-fixture',object:'chat.completion',created:1,model:'gpt-4o',choices:[{index:0,finish_reason:'tool_calls',message:{role:'assistant',content:null,tool_calls:[{id:done?'finish-http':'question-http',type:'function',function:{name,arguments:JSON.stringify(args)}}]}}],usage:{prompt_tokens:100,completion_tokens:50,total_tokens:150}});
    } catch { reply(400, {error:{message:'Malformed JSON'}}); }
  });
}).listen(process.env.PORT || 4011, '127.0.0.1');
