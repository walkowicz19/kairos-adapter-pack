import json
import unittest
from unittest.mock import patch
import httpx
from kairos_adapters.probe import probe_tools

REPO="Walkowicz/kairos-sophron-3.5-4b"
class TestProbe(unittest.TestCase):
    def run_probe(self,endpoint,invalid=False):
        count=[]
        def mock(req):
            body=json.loads(req.content);count.append(body)
            args=json.dumps({"value":"WRONG" if invalid else "KAIROS_PROBE"})
            if endpoint=="chat/completions":
                msg=({"role":"assistant","content":None,"tool_calls":[{"id":"call1","type":"function","function":{"name":"kairos_echo","arguments":args}}]} if len(count)==1 else {"role":"assistant","content":"KAIROS_OK"})
                return httpx.Response(200,json={"choices":[{"message":msg}]})
            items=([{"type":"function_call","call_id":"call1","name":"kairos_echo","arguments":args}] if len(count)==1 else [{"type":"message","content":[{"type":"output_text","text":"KAIROS_OK"}]}])
            return httpx.Response(200,json={"output":items})
        real=httpx.Client
        with patch("kairos_adapters.probe.httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(mock),**kw)):
            result=probe_tools("http://localhost:8765",REPO,endpoint)
        return result,count

    def test_chat_tool_roundtrip(self):
        result,calls=self.run_probe("chat/completions")
        self.assertEqual(result["status"],"passed")
        self.assertEqual(calls[1]["messages"][-1]["tool_call_id"],"call1")

    def test_responses_tool_roundtrip(self):
        result,calls=self.run_probe("responses")
        self.assertEqual(result["status"],"passed")
        self.assertEqual(calls[1]["input"][-1]["call_id"],"call1")

    def test_bad_tool_no_followup(self):
        result,calls=self.run_probe("responses",True)
        self.assertEqual(result["status"],"failed")
        self.assertEqual(len(calls),1)

if __name__=="__main__":unittest.main()
