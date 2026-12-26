import unittest
from lab_core import BASELINE,validate,digest,decode_packet,Result,GitHub,public_summary
class SafetyTests(unittest.TestCase):
    def test_digest(self): self.assertEqual(digest(BASELINE),digest(dict(reversed(list(BASELINE.items())))))
    def test_reject_payload(self):
        for kwargs in ({'action':'write'},{'action':'execute'},{'command':'00010000'},{'schema_version':True},{'experiment_id':'../x'},{'duration_seconds':30}):
            with self.assertRaises(ValueError): validate(dict(BASELINE,**kwargs))
    def test_notify(self):
        p=dict(BASELINE,action='monitor_notifications',service='B610',characteristic='B612',duration_seconds=30)
        self.assertEqual(validate(p),p)
        for kwargs in ({'characteristic':'B611'},{'service':'B510'},{'duration_seconds':121},{'duration_seconds':True},{'raw':'1234'}):
            with self.assertRaises(ValueError): validate(dict(p,**kwargs))
    def test_decoder(self):
        self.assertTrue(decode_packet(bytes.fromhex('000102010203'))['checksum_valid'])
        self.assertFalse(decode_packet(bytes.fromhex('000102010204'))['checksum_valid'])
        self.assertIsNone(decode_packet(b'\x01')['checksum_valid'])
    def test_public_redaction(self):
        r=Result(BASELINE)
        r.log('notification',service='B610',characteristic='B612',packet=decode_packet(b'\xde\xad\xbe\xef'))
        r.log('target_advertisement',rssi=-40,uuid='secret-id')
        r.log('startup_error',error_type='secret-token')
        r.finish('complete')
        summary=public_summary(r)
        self.assertEqual(summary['events'], [
            {'event':'notification','service':'B610','characteristic':'B612','packet_length':4},
            {'event':'target_advertisement'},
            {'event':'startup_error'}])
        self.assertNotIn('started_at',summary)
        self.assertNotIn('finished_at',summary)
        for secret in ['DEADBEEF','secret-id','secret-token']:
            self.assertNotIn(secret,str(summary))
    def test_limit(self):
        r=Result(BASELINE)
        for _ in range(301): r.log('connected')
        self.assertEqual(r.data['dropped_events'],1)
        with self.assertRaises(ValueError): public_summary(r)
    def test_repo_identity(self):
        g=GitHub('example'); g._request=lambda *a:{'full_name':'wrong/repo','default_branch':'main'}
        with self.assertRaises(ValueError): g.fetch()
    def test_upload_is_sanitized(self):
        g=GitHub('example'); r=Result(BASELINE); r.finish('complete'); requests=[]
        def mock(path,method='GET',body=None):
            if path=='': return {'full_name':'hambonesoftware/AI-Hardware-Lab','default_branch':'main'}
            requests.append((path,method,body)); return {'content':{'path':path.split('/contents/')[1]}}
        g._request=mock; p=g.upload(r)
        self.assertTrue(p.startswith('results/NC3-001-enumerate/'))
        self.assertEqual(requests[0][1],'PUT')
if __name__=='__main__': unittest.main()
