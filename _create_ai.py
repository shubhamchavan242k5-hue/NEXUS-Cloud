
import pathlib
src = """
NEXUS CLOUD - Free AI Engine powered by Groq (Llama 3.1)
"""
src += """import os
import json
from groq import Groq


def get_client():
    from django.conf import settings
    return Groq(api_key=getattr(settings, 'GROQ_API_KEY', ''))


def extract_text_from_file(path, ext=None):
    if ext is None:
        ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, 'rb') as f:
            raw = f.read()
        if ext == '.pdf':
            try:
                import PyPDF2
                reader = PyPDF2.PdfReader(path)
                text = ''
                for page in reader.pages[:10]:
                    text += page.extract_text() or ''
                return text
            except:
                return raw.decode('utf-8', errors='ignore')[:8000]
        elif ext == '.docx':
            try:
                import zipfile, io
                from xml.etree import ElementTree
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    with z.open('word/document.xml') as doc_xml:
                        tree = ElementTree.parse(doc_xml)
                        text = ''
                        for t in tree.getroot().iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'):
                            if t.text: text += t.text
                        return text
            except:
                return ''
        elif ext in ('.txt','.md','.py','.js','.html','.css','.json','.csv','.log','.xml'):
            return raw.decode('utf-8', errors='ignore')[:10000]
        elif ext in ('.png','.jpg','.jpeg','.gif'):
            return f'Image: {os.path.basename(path)}, {len(raw)} bytes'
        elif ext in ('.mp4','.mov','.mp3','.wav'):
            return f'Media: {os.path.basename(path)}, {len(raw)} bytes'
        else:
            return raw.decode('utf-8', errors='ignore')[:5000]
    except:
        return ''


def ai_summarize(content, filename=''):
    if not content or len(content.strip()) < 30:
        return 'Content too short to summarize.'
    truncated = content[:6000]
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Summarize the document in 3-5 bullet points. One bullet per line starting with bullet_char.'},
            {'role': 'user', 'content': f'Document: {filename}:

{truncated}'}
        ],
        temperature=0.3, max_tokens=500
    )
    return resp.choices[0].message.content.strip()


def ai_auto_tag(content, filename=''):
    if not content or len(content.strip()) < 20:
        return {'tags': [], 'suggested_folder': '/Uncategorized'}
    truncated = content[:4000]
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Classify file. Return JSON: {"tags":[...], "suggested_folder":"/path"}. Folders: /HR/Resumes, /Finance, /Legal, /Reports, /Academic, /Development, /Documents, /Uncategorized. ONLY JSON.'},
            {'role': 'user', 'content': f'File: {filename}

{truncated}'}
        ],
        temperature=0.2, max_tokens=200
    )
    try:
        text = resp.choices[0].message.content.strip()
        s, e = text.find('{'), text.rfind('}')+1
        if s >= 0 and e > s: return json.loads(text[s:e])
    except: pass
    return {'tags': [], 'suggested_folder': '/Uncategorized'}


def ai_smart_organize(files_data):
    fl = chr(10).join([f"- {x['name']} ({x['size']}, {x['ext']})" for x in files_data[:20]])
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Organize files into folders. Return JSON array: [{"folder":"/path","files":[...]}]. ONLY JSON.'},
            {'role': 'user', 'content': f'Files:
{fl}'}
        ],
        temperature=0.3, max_tokens=800
    )
    try:
        text = resp.choices[0].message.content.strip()
        s, e = text.find('['), text.rfind(']')+1
        if s >= 0 and e > s: return json.loads(text[s:e])
    except: pass
    return []


def ai_nl_search(query, files_context):
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Search files. Return JSON array of matching file IDs (ints). [1,5,3]. ONLY JSON array.'},
            {'role': 'user', 'content': f'Query: {query}

Files:
{files_context}'}
        ],
        temperature=0.1, max_tokens=200
    )
    try:
        text = resp.choices[0].message.content.strip()
        s, e = text.find('['), text.rfind(']')+1
        if s >= 0 and e > s: return json.loads(text[s:e])
    except: pass
    return []


def ai_content_qa(content, question, filename=''):
    if not content or len(content.strip()) < 30:
        return 'Content too short.'
    truncated = content[:5000]
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Answer questions about documents accurately and concisely.'},
            {'role': 'user', 'content': f'Doc: {filename}

{truncated}

Q: {question}'}
        ],
        temperature=0.3, max_tokens=500
    )
    return resp.choices[0].message.content.strip()


def ai_anomaly_detect(file_stats):
    stats = json.dumps(file_stats, indent=2)[:3000]
    client = get_client()
    resp = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[
            {'role': 'system', 'content': 'Security analyst. Return JSON: {"alerts":[{"type":"..","severity":"high","description":".."}], "security_score":85}. ONLY JSON.'},
            {'role': 'user', 'content': f'Patterns:
{stats}'}
        ],
        temperature=0.2, max_tokens=500
    )
    try:
        text = resp.choices[0].message.content.strip()
        s, e = text.find('{'), text.rfind('}')+1
        if s >= 0 and e > s: return json.loads(text[s:e])
    except: pass
    return {'alerts': [], 'security_score': 85}
"""
pathlib.Path('django_backend/ai_service.py').write_text(src, encoding='utf-8')
print('ai_service.py created')
