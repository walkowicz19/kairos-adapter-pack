import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from kairos_adapters.gateway import create_app,check_config
from kairos_adapters.profiles import setup,PROTOCOLS
from kairos_adapters.runtime import configure
from kairos_adapters.policy import prepare_request
from kairos_adapters.probe import probe_tools

ROOT=Path(__file__).resolve().parents[1]/"registry"
SOP="Walkowicz/kairos-sophron-3.5-4b"
SOT="Walkowicz/kairos-sotos-3.5-1.7b"
CFG={"endpoints":["chat/completions","responses","messages","messages/count_tokens"],"max_parallel":2,
     "upstreams":{"one":{"base_url":"http://one.invalid/v1","endpoints":["chat/completions","responses"],"token_env":"UPSTREAM_ONE"},"two":{"base_url":"http://two.invalid/v1","endpoints":["messages","messages/count_tokens"],"token_env":"UPSTREAM_TWO","auth_style":"x-api-key"}},
     "models":{SOP:{"id":"sophron","upstream":"one"},SOT:{"id":"sotos","upstream":"two"}}}
class ExpandedTests(unittest.TestCase):
    def test_profiles_all(self):
        for name in PROTOCOLS:
            with self.subTest(harness=name),tempfile.TemporaryDirectory() as t:
                result=setup(ROOT,SOP,name,"http://localhost:8765/v1",t,4096)
                self.assertTrue(Path(result["file"]).is_file())
                self.assertEqual(result["required_endpoint"],PROTOCOLS[name])
                self.assertEqual(result["status"],"generated_not_certified")
                self.assertNotIn("/v1/v1",Path(result["file"]).read_text())

    def test_configure_model(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"gateway.json"
            configure(ROOT,SOP,"llama-cpp","foo",None,["chat/completions"],path)
            check_config(json.loads(path.read_text()))
            with self.assertRaises(ValueError):
                configure(ROOT,"Walkowicz/kairos-pi-2.0-low","llama-cpp","foo",None,["chat/completions"],Path(t)/"bad.json")

    def test_routing_headers_and_protocols(self):
        requests=[]
        def mock(req):
            requests.append(req)
            return httpx.Response(200,json={"content":[{"type":"text","text":"ok"}]})
        with patch.dict(os.environ,{"UPSTREAM_ONE":"one-key","UPSTREAM_TWO":"two-key","KAIROS_GATEWAY_TOKEN":"gateway-key"}):
            with TestClient(create_app(CFG,httpx.MockTransport(mock))) as c:
                h={"x-api-key":"gateway-key","anthropic-version":"2023-06-01"}
                self.assertEqual(c.post("/v1/messages",headers=h,json={"model":SOT,"max_tokens":10}).status_code,200)
                self.assertEqual(requests[-1].url.host,"two.invalid")
                self.assertEqual(requests[-1].headers["x-api-key"],"two-key")
                self.assertEqual(requests[-1].headers["anthropic-version"],"2023-06-01")
                self.assertEqual(json.loads(requests[-1].content)["model"],"sotos")
                self.assertEqual(c.post("/v1/messages/count_tokens",headers=h,json={"model":SOT}).status_code,200)
                self.assertEqual(c.post("/v1/responses",headers=h,json={"model":SOP}).status_code,200)
                self.assertEqual(requests[-1].url.host,"one.invalid")
                self.assertEqual(requests[-1].headers["authorization"],"Bearer one-key")
                self.assertNotIn("x-api-key",requests[-1].headers)
                self.assertEqual(c.post("/v1/messages",headers=h,json={"model":SOP}).status_code,400)

    def test_character_budget(self):
        with self.assertRaises(ValueError):
            prepare_request({"messages":[{"role":"user","content":"X"*100}]},"chat/completions",{"max_input_chars":50})
        d=prepare_request({"model":SOT},"messages",{"max_output_tokens":16})
        self.assertEqual(d["max_tokens"],16)
        self.assertNotIn("max_tokens",prepare_request({},"messages/count_tokens",{"max_output_tokens":16}))

    def test_messages_tool_probe(self):
        bodies=[]
        def fake(req):
            bodies.append(json.loads(req.content))
            return httpx.Response(200,json={"content":[{"type":"tool_use","id":"tool1","name":"kairos_echo","input":{"value":"KAIROS_PROBE"}}] if len(bodies)==1 else [{"type":"text","text":"KAIROS_OK"}]})
        real=httpx.Client
        with patch("kairos_adapters.probe.httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(fake),**kw)):
            result=probe_tools("http://localhost:8765",SOT,"messages")
        self.assertEqual(result["status"],"passed")
        self.assertEqual(bodies[1]["messages"][-1]["content"][0]["tool_use_id"],"tool1")

    def test_test_suite_routes(self):
        from kairos_adapters.suite import run_suite
        with patch("kairos_adapters.suite.probe",return_value={"status":"passed","latency_ms":10}),patch("kairos_adapters.suite.probe_tools",return_value={"status":"passed"}),patch("kairos_adapters.suite.doctor",return_value={}):
            report=run_suite(CFG,ROOT,"http://localhost:8765",True,2)
        self.assertEqual(len(report["results"]),3)
        self.assertTrue(all(x["status"]=="passed" and len(x["runs"])==2 for x in report["results"]))
