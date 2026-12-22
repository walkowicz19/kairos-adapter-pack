import json
import os
import unittest
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from kairos_adapters.gateway import create_app

REPO="Walkowicz/kairos-sophron-3.5-4b"
CFG={"upstream":"http://runtime.invalid/v1","models":{REPO:"runtime-model"},"endpoints":["chat/completions","responses"],"model_profiles":{REPO:{"max_output_tokens":512}}}

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        def mock(req):
            body=json.loads(req.content)
            self.calls.append((req,body))
            if body.get("stream"):
                return httpx.Response(200,headers={"content-type":"text/event-stream"},content=b'data: {"test":1}\n\ndata: [DONE]\n\n')
            if req.url.path.endswith("responses"):
                return httpx.Response(200,json={"output":[{"type":"message","content":[{"type":"output_text","text":"OK"}]}]})
            return httpx.Response(200,json={"choices":[{"message":{"role":"assistant","content":"OK"}}]})
        self.env=patch.dict(os.environ,{"KAIROS_GATEWAY_TOKEN":"test-gateway","KAIROS_UPSTREAM_TOKEN":"test-upstream"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client=TestClient(create_app(CFG,transport=httpx.MockTransport(mock)))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
        self.headers={"authorization":"Bearer test-gateway"}

    def test_auth(self):
        self.assertEqual(self.client.get("/v1/models").status_code,401)
        self.assertEqual(self.client.get("/v1/models",headers=self.headers).json()["data"][0]["id"],REPO)

    def test_chat_routing(self):
        r=self.client.post("/v1/chat/completions",json={"model":REPO,"messages":[{"role":"user","content":"test"}]},headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.calls[-1][1]["model"],"runtime-model")
        self.assertEqual(self.calls[-1][0].headers["authorization"],"Bearer test-upstream")
        self.assertEqual(self.calls[-1][1]["max_tokens"],512)

    def test_responses_routing(self):
        r=self.client.post("/v1/responses",json={"model":REPO,"input":"test"},headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.calls[-1][0].url.path,"/v1/responses")
        self.assertEqual(self.calls[-1][1]["max_output_tokens"],512)

    def test_stream(self):
        r=self.client.post("/v1/chat/completions",json={"model":REPO,"messages":[],"stream":True},headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertIn("data: [DONE]",r.text)
        # Subsequent request proves semaphore released.
        self.assertEqual(self.client.post("/v1/responses",json={"model":REPO,"input":"test"},headers=self.headers).status_code,200)

    def test_reject_unknown(self):
        self.assertEqual(self.client.post("/v1/responses",json={"model":"not-a-model"},headers=self.headers).status_code,400)
        self.assertEqual(self.client.post("/v1/embeddings",json={"model":REPO},headers=self.headers).status_code,404)
        self.assertEqual(self.calls,[])

    def test_reject_over_budget(self):
        r=self.client.post("/v1/responses",json={"model":REPO,"max_output_tokens":513},headers=self.headers)
        self.assertEqual(r.status_code,400)
        self.assertEqual(self.calls,[])

    def test_no_redirect(self):
        with TestClient(create_app(CFG,transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={"Location":"http://another.invalid"})))) as c:
            self.assertEqual(c.post("/v1/responses",json={"model":REPO},headers=self.headers).status_code,502)

    def test_size_limit(self):
        with TestClient(create_app({**CFG,"max_request_bytes":30},transport=httpx.MockTransport(lambda req: httpx.Response(200))) ) as c:
            self.assertEqual(c.post("/v1/responses",json={"model":REPO,"input":"long"},headers=self.headers).status_code,413)

if __name__=="__main__":unittest.main()
