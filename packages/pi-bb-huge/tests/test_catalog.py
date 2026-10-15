import importlib.util
from pathlib import Path
import tempfile
import unittest
p = Path(__file__).resolve().parents[1] / 'scripts/crawl_catalog.py'
spec = importlib.util.spec_from_file_location('crawl', p); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
PAGE1 = '<h2>All packages</h2><div>1-2 / 3</div><h3><a href="/packages/alpha"><span>alpha</span></a></h3><h3><a href="/packages/@a/b">@a/b</a></h3><a href="/packages?page=2">Next &rarr;</a>'
PAGE2 = '<div>3-3 / 3</div><h3><a href="/packages/gamma">gamma</a></h3><a href="/packages">Previous</a>'
class CatalogTests(unittest.TestCase):
 def test_parse_scoped_names_and_pagination(self):
  x=module.parse_page(PAGE1); self.assertEqual(x['reportedTotal'],3); self.assertEqual(x['items'][1]['name'],'@a/b');self.assertEqual(x['next'],'https://pi.dev/packages?page=2')
 def test_complete_inventory_is_not_security_audit(self):
  with tempfile.TemporaryDirectory() as d:
   x=module.collect(lambda u: PAGE2 if 'page=2' in u else PAGE1,Path(d));self.assertTrue(x['catalogComplete']);self.assertFalse(x['securityAuditComplete']);self.assertEqual(x['uniquePackages'],3)
 def test_page_cap_never_claims_complete(self):
  with tempfile.TemporaryDirectory() as d:
   x=module.collect(lambda u:PAGE1,Path(d),max_pages=1);self.assertFalse(x['catalogComplete'])
 def test_fetch_failure_retains_partial_results(self):
  def fetch(u):
   if 'page=2' in u:raise ConnectionError('fixture unavailable')
   return PAGE1
  with tempfile.TemporaryDirectory() as d:
   x=module.collect(fetch,Path(d));self.assertEqual(x['uniquePackages'],2);self.assertFalse(x['catalogComplete']);self.assertEqual(len(x['failures']),1)
 def test_changed_page_layout_is_explicit_failure(self):
  with tempfile.TemporaryDirectory() as d:
   x=module.collect(lambda u:'<p>No cards</p>',Path(d));self.assertFalse(x['catalogComplete']);self.assertIn('No catalog cards',x['failures'][0]['error'])
 def test_only_pi_catalog_is_allowed(self):
  for u in ['http://pi.dev/packages','https://pi.dev.evil.test/packages','https://pi.dev/account','https://github.com/a/b']:
   self.assertFalse(module.allowed(u))
 def test_detail_extracts_version_and_repo_not_exec(self):
  x=module.parse_detail('<p>Version 1.2.3</p><a href="https://github.com/a/b">repo</a>',module.BASE+'/alpha');self.assertEqual(x['version'],'1.2.3');self.assertEqual(x['repository'],'https://github.com/a/b');self.assertFalse(x['sourceAudited'])
if __name__=='__main__':unittest.main()
