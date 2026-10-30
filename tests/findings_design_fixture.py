"""Disposable synthetic findings for desktop/mobile design and browser checks."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from werkzeug.serving import make_server
from tests.test_ui_fragments import UIFragmentTests
from app import db
from app.models import Finding
case=UIFragmentTests();case.setUp()
with case.app.app_context():
    existing=db.session.get(Finding,case.fid)
    existing.title='Cross-tenant access to project exports';existing.target='api.example.test /v1/projects';existing.status='discovered';existing.agent='opencode';existing.cvss=8.1;existing.cwe='CWE-639';existing.tags=['idor','api']
    for title,target,severity,status,agent,score,tags in [
        ('Unrestricted redirect in OAuth callback','accounts.example.test','critical','debugging','opencode',9.1,['oauth']),
        ('Stored script injection in workspace notes','app.example.test /notes','high','confirmed','opencode',7.5,['xss','stored']),
        ('Internal endpoint disclosed by preview service','preview.example.test','medium','discovered','opencode',5.3,['ssrf']),
        ('Expired invitation accepts a new team member','app.example.test /invite','medium','reported','opencode',4.8,['workflow']),
        ('Verbose errors disclose framework paths','api.example.test','low','discovered','manual',3.1,['disclosure']),
        ('Missing hardening header on static responses','static.example.test','informational','denied','opencode',0.0,['headers']),
        ('Predictable account identifier in profile URL','accounts.example.test /profile','low','duplicate','opencode',2.5,['idor']),
    ]:
        row=Finding(program_id=case.pid,title=title,target=target,severity=severity,status=status,agent=agent,cvss=score,platform='private');row.tags=tags;db.session.add(row)
    db.session.commit()
server=make_server('127.0.0.1',0,case.app,threaded=True)
print(f'http://127.0.0.1:{server.server_port}',flush=True)
try:server.serve_forever()
except KeyboardInterrupt:pass
finally:server.server_close();case.tearDown()
