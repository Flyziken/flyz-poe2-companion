import io,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
import chatgpt_oauth as o

class OAuthTest(unittest.TestCase):
    def test_sse_completed_and_failed(self):
        def response(*events):return [b'data: '+json.dumps(e).encode()+b'\n' for e in events]
        self.assertEqual(o.parse_sse(response({'type':'response.output_text.delta','delta':'{"ok":true}'},{'type':'response.completed'})),{'ok':True})
        with self.assertRaises(ValueError):o.parse_sse(response({'type':'response.output_text.delta','delta':'{}'}))
        with self.assertRaises(ValueError):o.parse_sse(response({'type':'response.failed','response':{'error':{'code':'subscription_sharing_usage_limit_exceeded'}}}))
    def test_refresh_scope_rotation_and_private_status(self):
        with tempfile.TemporaryDirectory() as d:
            c=o.ChatGPT(d);account='a'*32
            c.accounts[account]={'client_id':'issued','email':'test@example.invalid','subject':'subject','access_token':'old','refresh_token':'refresh','id_token':'verified','expiry':1,'scopes':[o.USAGE]}
            def send(url,body=None,**kw):
                self.assertEqual(url,o.TOKEN_URL);self.assertEqual(body['client_id'],'issued');self.assertNotIn('scope',body)
                return {'access_token':'new','refresh_token':'rotated','expires_in':3600,'token_type':'Bearer','id_token':'unvalidated'}
            with patch.object(o,'request',side_effect=send):self.assertEqual(c.access(account),'new')
            self.assertEqual(c.accounts[account]['refresh_token'],'rotated');self.assertEqual(c.accounts[account]['id_token'],'verified')
            self.assertNotIn('rotated',json.dumps(c.status()));self.assertNotIn('access_token',json.dumps(c.status()))
            self.assertEqual(o.ChatGPT(d).accounts[account]['access_token'],'new')
    def test_model_catalog_and_image_request(self):
        with tempfile.TemporaryDirectory() as d:
            c=o.ChatGPT(d);account='a'*32
            c.accounts[account]={'access_token':'dummy','expiry':time.time()+3600,'scopes':[o.USAGE]}
            with patch.object(o,'request',return_value={'models':[{'slug':'gpt-test','display_name':'Test','visibility':'list'},{'slug':'hidden','visibility':'hidden'}]}):
                self.assertEqual(c.models(account),[{'slug':'gpt-test','name':'Test'}])
            def send(url,body,token,stream):
                self.assertEqual(url,o.RESOURCE+'/responses');self.assertFalse(body['store']);self.assertTrue(body['stream'])
                self.assertEqual(body['model'],'gpt-test');self.assertEqual(body['reasoning'],{'effort':'low'});self.assertEqual([x['type'] for x in body['input'][0]['content']],['input_text','input_image','input_image'])
                return io.BytesIO(b'data: {"type":"response.output_text.delta","delta":"{}"}\n\ndata: {"type":"response.completed"}\n')
            with patch.object(o,'request',side_effect=send):self.assertEqual(c.complete(account,'gpt-test','test',[{'mime':'image/png','data':'AAAA'},{'mime':'image/jpeg','data':'BBBB'}],effort='low'),{})
            with self.assertRaises(ValueError):c.complete(account,'gpt-test','test',{'mime':'video/mp4','data':'AAAA'})
    def test_registration_state_and_pkce_loopback(self):
        import urllib.request
        with tempfile.TemporaryDirectory() as d:
            c=o.ChatGPT(d);urls=[]
            def fake_request(url,body=None,**kw):
                self.assertEqual(url,o.TOKEN_URL);q=parse_qs(urlsplit(urls[0]).query)
                self.assertEqual(body['client_id'],'oaiapp_test');self.assertEqual(body['redirect_uri'],q['redirect_uri'][0])
                import hashlib
                self.assertEqual(o.b64url(hashlib.sha256(body['code_verifier'].encode()).digest()),q['code_challenge'][0])
                return {'access_token':'access','refresh_token':'refresh','id_token':'verified','expires_in':3600,'scope':o.SCOPE}
            with patch.object(o,'jwt_ready',return_value=True),patch.object(o.webbrowser,'open',side_effect=lambda u: urls.append(u)),patch.object(o,'request',side_effect=fake_request),patch.object(o,'verify_id',return_value={'sub':'subject','email':'test@example.invalid'}):
                c.start();q=parse_qs(urlsplit(urls[0]).query)
                self.assertEqual(q['client_id'],['dynamic_agent_client']);self.assertEqual(q['agent_name_hint'],[o.APP])
                self.assertEqual(q['ext_agent_host_id'],[c.host()])
                with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(q['redirect_uri'][0]+'?state=bad')
                urllib.request.urlopen(q['redirect_uri'][0]+'?state='+q['state'][0]+'&client_id=oaiapp_test&code=abc').read()
                for _ in range(100):
                    if not c.pending:break
                    time.sleep(.02)
                self.assertFalse(c.pending);self.assertEqual(len(c.accounts),1);self.assertTrue(c.status()['accounts'][0]['plan'])
    def test_signature_validation(self):
        if not o.jwt_ready():self.skipTest('optional OAuth dependencies missing')
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from jwt.algorithms import RSAAlgorithm
        private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk=json.loads(RSAAlgorithm.to_jwk(private.public_key()));jwk.update(kid='test',use='sig')
        raw=jwt.encode({'iss':o.AUTH,'sub':'me','aud':'client','nonce':'nonce','exp':time.time()+60},private,algorithm='RS256',headers={'kid':'test'})
        with patch.object(o,'discovery',return_value={'jwks_uri':o.AUTH+'/jwks'}),patch.object(o,'request',return_value={'keys':[jwk]}):
            self.assertEqual(o.verify_id(raw,'client','nonce')['sub'],'me')
            with self.assertRaises(ValueError):o.verify_id(raw,'other','nonce')
            with self.assertRaises(ValueError):o.verify_id(raw,'client','wrong')
if __name__=='__main__':unittest.main()
