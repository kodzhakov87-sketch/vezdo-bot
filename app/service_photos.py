"""Private service photos and resumable Telegram delivery in the existing database."""
from __future__ import annotations
import hashlib
import html
import io
import json
import sqlite3
import time
import uuid
import warnings
from aiohttp import FormData
from PIL import Image, ImageOps, UnidentifiedImageError
from app.estate import LeadStore
from app.service_site import notification_messages
from app.client_portal import PortalStore

MAX_PHOTO_BYTES=5*1024*1024
PHOTO_RETENTION=30*86400


def sanitise_photo(data: bytes, mime: str) -> bytes:
    if not data or len(data)>MAX_PHOTO_BYTES:
        raise ValueError('photo_size')
    allowed={'image/jpeg':'JPEG','image/png':'PNG','image/webp':'WEBP'}
    if mime not in allowed:raise ValueError('photo_type')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format!=allowed[mime] or source.width*source.height>16_000_000 or max(source.size)>8192 or getattr(source,'n_frames',1)!=1:
                    raise ValueError('photo_dimensions')
                source.load()
                oriented=ImageOps.exif_transpose(source)
                oriented.thumbnail((2048,2048))
                # A fresh canvas excludes EXIF, GPS, text chunks and embedded profiles.
                clean=Image.new('RGB',oriented.size,'white')
                if oriented.mode in {'RGBA','LA'}:
                    rgba=oriented.convert('RGBA');clean.paste(rgba,mask=rgba.getchannel('A'))
                else:clean.paste(oriented.convert('RGB'))
                out=io.BytesIO();clean.save(out,format='JPEG',quality=88,optimize=True)
                return out.getvalue()
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning) as exc:
        raise ValueError('photo_invalid') from exc


class ServiceLeadStore(LeadStore):
    def __init__(self,path):
        super().__init__(path)
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS service_attachments (
                lead_id TEXT PRIMARY KEY REFERENCES estate_leads(id) ON DELETE CASCADE,
                mime TEXT NOT NULL, sha256 TEXT NOT NULL, data BLOB NOT NULL, created_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS service_delivery_progress (
                lead_id TEXT NOT NULL REFERENCES estate_leads(id) ON DELETE CASCADE,
                chat_id INTEGER NOT NULL, part TEXT NOT NULL, message_id INTEGER NOT NULL,
                confirmed_at INTEGER NOT NULL, PRIMARY KEY(lead_id,chat_id,part));''')
        # The database (including photo BLOBs) lives outside the HTTP/static tree.
        path.chmod(0o600)
        self.portal = PortalStore(self)

    def connect(self):
        db=super().connect();db.execute('PRAGMA foreign_keys=ON');return db

    def save(self,payload,key,chats,owner=None):
        return self._save_request(payload,key,chats,None,owner)

    def save_photo_request(self,payload,key,chats,photo,owner=None):
        return self._save_request(payload,key,chats,photo,owner)

    def _save_request(self,payload,key,chats,photo,owner=None):
        try:uuid.UUID(key)
        except (ValueError,TypeError,AttributeError) as exc:raise ValueError('Invalid request identifier') from exc
        if photo is not None:
            payload={**payload,'attachment':{'sha256':hashlib.sha256(photo).hexdigest(),'mime':'image/jpeg','size':len(photo)}}
        encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True)
        digest=hashlib.sha256(encoded.encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            prior=db.execute('SELECT id,payload_hash,payload FROM estate_leads WHERE request_key=?',(key,)).fetchone()
            if prior:
                prior_hash=prior['payload_hash']
                # Replays from before the country field was added must keep their receipt.
                if payload.get('platform')=='services' and prior_hash!=digest:
                    from app.site_config import DEFAULT_COUNTRY
                    previous=json.loads(prior['payload'])
                    if 'country' not in previous:
                        previous['country']=DEFAULT_COUNTRY
                        prior_hash=hashlib.sha256(json.dumps(previous,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                if prior_hash!=digest:raise ValueError('Request identifier already used')
                return prior['id']
            identifier=uuid.uuid4().hex[:12].upper();now=int(time.time())
            db.execute('INSERT INTO estate_leads(id,request_key,payload_hash,created_at,payload) VALUES(?,?,?,?,?)',(identifier,key,digest,now,encoded))
            if payload.get('platform') == 'services':
                self.portal.own(db,identifier,owner)
                if payload.get('role')=='client':
                    self.portal.customers.capture(db,'service',identifier,owner,payload.get('answers',{}))
            if photo is not None:
                db.execute('INSERT INTO service_attachments VALUES(?,?,?,?,?)',(identifier,'image/jpeg',payload['attachment']['sha256'],photo,now))
            db.executemany('INSERT INTO estate_deliveries(lead_id,chat_id) VALUES(?,?)',[(identifier,chat) for chat in chats])
        return identifier

    def attachment(self,identifier):
        with self.connect() as db:
            row=db.execute('SELECT data FROM service_attachments WHERE lead_id=?',(identifier,)).fetchone()
        return bytes(row['data']) if row else None

    def delivery_parts(self,identifier,chat):
        with self.connect() as db:
            return {row['part'] for row in db.execute('SELECT part FROM service_delivery_progress WHERE lead_id=? AND chat_id=?',(identifier,chat))}

    def record_part(self,identifier,chat,part,message_id):
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO service_delivery_progress VALUES(?,?,?,?,?)',(identifier,chat,part,message_id,int(time.time())))

    def purge_photos(self,now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as db:
            # Never expire a photo before its queued delivery has completed.
            db.execute('DELETE FROM service_attachments WHERE created_at<? AND NOT EXISTS (SELECT 1 FROM estate_deliveries d WHERE d.lead_id=service_attachments.lead_id AND d.delivered_at IS NULL)',(now-PHOTO_RETENTION,))

    def delete(self,identifier):
        with self.connect() as db:
            db.execute('DELETE FROM estate_deliveries WHERE lead_id=?',(identifier,))
            db.execute('DELETE FROM estate_leads WHERE id=?',(identifier,))


async def deliver_service_request(session,store,item,token,*,api_base=None):
    """Persist each successful Telegram response before continuing to the next part."""
    import asyncio
    payload=json.loads(item['payload']);identifier=item['id'];chat=item['chat_id']
    confirmed=await asyncio.to_thread(store.delivery_parts,identifier,chat)
    base=api_base or 'https://api.telegram.org/bot'+token
    for index,text in enumerate(notification_messages(identifier,payload)):
        part='text:'+str(index)
        if part in confirmed:continue
        async with session.post(base+'/sendMessage',json={'chat_id':chat,'text':text,'parse_mode':'HTML'}) as response:
            result=await response.json()
        if not result.get('ok'):raise RuntimeError('Telegram notification not confirmed')
        await asyncio.to_thread(store.record_part,identifier,chat,part,result['result']['message_id'])
    if payload.get('attachment') and 'photo' not in confirmed:
        photo=await asyncio.to_thread(store.attachment,identifier)
        if photo is None:raise RuntimeError('Private photo is missing')
        form=FormData();form.add_field('chat_id',str(chat));form.add_field('caption','VEZDOM · Фото к заявке '+identifier)
        form.add_field('photo',photo,filename='request-'+identifier+'.jpg',content_type='image/jpeg')
        async with session.post(base+'/sendPhoto',data=form) as response:result=await response.json()
        if not result.get('ok'):raise RuntimeError('Telegram photo not confirmed')
        await asyncio.to_thread(store.record_part,identifier,chat,'photo',result['result']['message_id'])
    await asyncio.to_thread(store.mark_delivered,identifier,chat)

async def read_photo_form(request):
    """Read exactly one bounded JSON part and one bounded image part."""
    if request.content_type!='multipart/form-data':raise ValueError('multipart_required')
    reader=await request.multipart();parts={}
    while True:
        part=await reader.next()
        if part is None:break
        if part.name not in {'request','photo'} or part.name in parts:raise ValueError('invalid_parts')
        maximum=MAX_PHOTO_BYTES if part.name=='photo' else 24*1024
        data=bytearray()
        while True:
            chunk=await part.read_chunk(size=64*1024)
            if not chunk:break
            data.extend(chunk)
            if len(data)>maximum:raise ValueError('photo_size' if part.name=='photo' else 'request_size')
        parts[part.name]=(bytes(data),part.headers.get('Content-Type','').split(';')[0].lower())
    if set(parts)!={'request','photo'}:raise ValueError('missing_parts')
    try:payload=json.loads(parts['request'][0].decode('utf-8'))
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:raise ValueError('invalid_request') from exc
    return payload,parts['photo'][0],parts['photo'][1]
