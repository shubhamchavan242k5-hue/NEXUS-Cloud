import base64, pathlib
data = base64.b64decode(pathlib.Path('ai_b64.txt').read_text().strip())
pathlib.Path('django_backend/ai_service.py').write_bytes(data)
print('ai_service.py created')
