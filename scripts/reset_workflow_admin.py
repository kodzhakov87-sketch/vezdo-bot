"""Run on the server as the application owner/root; never pass passwords in argv."""
import getpass
import json
import os
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.estate_web import EstateSettings
from app.service_photos import ServiceLeadStore
from app.service_workflow import password_record

settings=EstateSettings()
target=settings.estate_manager_credentials or settings.estate_database_path.parent/'manager-credentials.json'
username=input('Manager username: ').strip()
password=getpass.getpass('New password (at least 16 characters): ')
if not username or len(username)>100 or len(password)<16 or password!=getpass.getpass('Repeat password: '):
    raise SystemExit('Credentials were not changed.')
target.parent.mkdir(parents=True,exist_ok=True)
temporary=target.with_suffix('.new')
temporary.write_text(json.dumps(password_record(username,password)))
os.chmod(temporary,0o600)
if target.exists():
    stat=target.stat();os.chown(temporary,stat.st_uid,stat.st_gid)
os.replace(temporary,target)
store=ServiceLeadStore(settings.estate_database_path)
with store.connect() as db:
    db.execute('DELETE FROM wf_admin_sessions')
print('Manager password changed; existing password sessions revoked.')
