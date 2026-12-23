import json
import unittest
import httpx
from agentqa.modelbench.provider import MeasuredSelector

class QwenTests(unittest.TestCase):
    def check_request(self,tag):
        def respond(req):
            body=json.loads(req.content)
            self.assertEqual(body['options']['num_predict'],128)
            if tag=='qwen3.5:9b':
                self.assertIs(body['think'],False)
            else:
                self.assertNotIn('think',body)
            return httpx.Response(200,json={'model':tag,'done':True,'done_reason':'stop','message':{'content':'{"action":"finish"}'}})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            selector=MeasuredSelector(client,tag,42,.2,30)
            self.assertEqual(selector.choose({'allowed_actions':['finish'],'recommended_action':'finish'}),'finish')
            self.assertEqual('think' in selector.calls[0],tag=='qwen3.5:9b')
    def test_qwen(self):self.check_request('qwen3.5:9b')
    def test_other(self):self.check_request('other:latest')
