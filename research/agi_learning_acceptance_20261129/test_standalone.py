import unittest,tempfile
from datetime import date
from standalone import *
D=date(2026,11,29)
P={'has_more':False,'results':[{'type':'paragraph','paragraph':{'rich_text':[{'plain_text':'OpenClaw functional parity. No additional spending, new schedules, production changes or independent agent activation. Single-prompt operating protocol'}]}}]}
class Tests(unittest.TestCase):
 def test_scope(self):self.assertIn('owned.readonly',compile_read('calendar',D)['scope'])
 def test_unknown(self):
  with self.assertRaises(ValueError):compile_read('send_email',D)
 def test_get(self):self.assertTrue(all(compile_read(o,D)['method']=='GET' for o in SCOPES))
 def test_redact(self):self.assertEqual(sanitize('bills',{'messages':[{'id':'private'}]}),{'count':1,'more':False})
 def test_cancel(self):self.assertEqual(sanitize('calendar',{'items':[{'status':'cancelled'},{'status':'confirmed'}]})['count'],1)
 def test_paginated_policy(self):
  with self.assertRaises(ValueError):sanitize('policy',{'has_more':True,'results':[]})
 def test_disabled(self):
  with self.assertRaises(PermissionError):run_fixture('unused',D,'',object())
 def test_full(self):
  f=FixtureTransport(dict(policy=P,calendar={'items':[{'status':'confirmed'}]},bills={'messages':[{'id':'fake'}]},packages={}))
  with tempfile.TemporaryDirectory() as t:r=run_fixture(t,D,'2026-11-29T08:00:00-08:00',f)
  self.assertTrue(r['procedure_verified']);self.assertFalse(r['underlying_obligations_confirmed']);self.assertEqual(f.calls,['policy','calendar','bills','packages'])
