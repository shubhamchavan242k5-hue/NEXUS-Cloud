import os, socket, PyPDF2, datetime
from datetime import timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, FileResponse, JsonResponse
from django.conf import settings
from django.utils import timezone

from django_backend.files.models import FileMetadata, SharedLink
from django_backend.cluster.models import StorageNode
from shared.protocol import send_msg, recv_msg, CMD_READ, CMD_DELETE
from shared.encryption import decrypt

from django.views.decorators.clickjacking import xframe_options_exempt
# --- LOCAL AI LIBRARIES ---
from sumy.parsers.plaintext import PlaintextParser
from sumy.nlp.tokenizers import Tokenizer
from sumy.summarizers.luhn import LuhnSummarizer
import nltk

# NLTK data setup
try:
    nltk.data.find('tokenizers/punkt')
    nltk.data.find('tokenizers/punkt_tab')
except LookupError:
    nltk.download('punkt')
    nltk.download('punkt_tab')

# =========================================================
# 1. MAIN DASHBOARD VIEW
# =========================================================
@login_required(login_url='login')
def dashboard_index(request):
    """Stats, Quota, aur File Registry dikhata hai."""
    nodes = StorageNode.objects.all()
    user_files = FileMetadata.objects.filter(owner=request.user).order_by('-last_updated')

    # Storage Quota Logic
    total_bytes = sum(f.size_bytes for f in user_files)
    total_mb = round(total_bytes / (1024 * 1024), 2)
    limit_mb = getattr(settings, 'USER_STORAGE_LIMIT_MB', 500)
    usage_percent = round((total_mb / limit_mb) * 100, 1) if limit_mb > 0 else 0
    if usage_percent > 100: usage_percent = 100

    # Analytics: file type distribution
    from collections import Counter
    type_counter = Counter()
    type_sizes = {}
    for f in user_files:
        ext = f.file_extension or '(no ext)'
        type_counter[ext] += 1
        type_sizes[ext] = type_sizes.get(ext, 0) + f.size_bytes

    type_labels = list(type_counter.keys())[:8]
    type_counts = [type_counter[t] for t in type_labels]
    type_sizes_mb = [round(type_sizes[t] / (1024*1024), 2) for t in type_labels]

    # Expiring soon (within 7 days)
    from datetime import timedelta
    soon = timezone.now() + timedelta(days=7)
    expiring_files = user_files.filter(expires_at__isnull=False, expires_at__lte=soon).count()

    # Starred files
    starred_count = user_files.filter(is_starred=True).count()

    # Recent activity
    from django_backend.files.models import FileEvent, Webhook
    recent_events = FileEvent.objects.filter(user=request.user)[:10]

    # Tags
    all_tags = set()
    for f in user_files:
        all_tags.update(f.tags_list)

    # Webhook count
    webhook_count = Webhook.objects.filter(user=request.user, is_active=True).count()

    # Version counts per file
    file_version_counts = {}
    for f in user_files:
        vc = f.versions.count()
        if vc > 0:
            file_version_counts[f.id] = vc

    # Anomaly alerts
    from django_backend.files.models import AnomalyAlert, FileAccessLog, RBACPolicy
    unresolved_alerts = AnomalyAlert.objects.filter(user=request.user, is_resolved=False).count()
    
    # RBAC policies
    user_policies = RBACPolicy.objects.filter(user=request.user)
    
    # Access stats
    total_accesses = FileAccessLog.objects.filter(user=request.user).count()
    recent_accesses = FileAccessLog.objects.filter(
        user=request.user,
        timestamp__gte=timezone.now() - timedelta(days=7)
    ).count()
    
    # Signed files
    signed_count = user_files.filter(signature_hash__isnull=False).exclude(signature_hash='').count()
    
    context = {
        'nodes': nodes,
        'files': user_files,
        'total_files': user_files.count(),
        'online_nodes': sum(1 for n in nodes if n.status == "online"),
        'total_mb': total_mb,
        'limit_mb': limit_mb,
        'usage_percent': usage_percent,
        'username': request.user.username,
        'type_labels_json': type_labels,
        'type_counts_json': type_counts,
        'type_sizes_mb_json': type_sizes_mb,
        'expiring_files': expiring_files,
        'starred_count': starred_count,
        'recent_events': recent_events,
        'all_tags': sorted(all_tags),
        'webhook_count': webhook_count,
        'file_version_counts': file_version_counts,
        'unresolved_alerts': unresolved_alerts,
        'total_accesses': total_accesses,
        'recent_accesses': recent_accesses,
        'signed_count': signed_count,
        'policy_count': user_policies.count(),
    }
    return render(request, "dashboard.html", context)


# =========================================================
# 2. FILE ACTIONS (Delete & Download)
# =========================================================
@login_required(login_url='login')
def delete_file_view(request, file_id):
    """File delete karne ka logic."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    local_path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    if os.path.exists(local_path):
        try: os.remove(local_path)
        except: pass
    file_obj.delete()
    return redirect('dashboard')

@login_required(login_url='login')
def download_file_view(request, file_id):
    """File download karne ka logic."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    local_path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    if os.path.exists(local_path):
        return FileResponse(open(local_path, 'rb'), as_attachment=True, filename=file_obj.filename)
    return HttpResponse("Error: File not found in local backup.", status=404)


# =========================================================
# 3. AI SUMMARIZER
# =========================================================
@login_required(login_url='login')
def ai_analyze_file(request, file_id):
    """AI content analysis karke 3 impactful lines deta hai."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    if file_obj.ai_summary:
        return JsonResponse({"summary": file_obj.ai_summary})

    path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    if not os.path.exists(path):
        return JsonResponse({"error": "Content missing locally."}, status=404)

    try:
        with open(path, 'rb') as f:
            raw_data = f.read()
        try:
            content = decrypt(raw_data).decode('utf-8', errors='ignore')
        except:
            content = raw_data.decode('utf-8', errors='ignore')

        if file_obj.filename.lower().endswith('.pdf'):
            pdf_text = ""
            with open(path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages: pdf_text += page.extract_text() or ""
            content = pdf_text

        if len(content.strip()) < 50:
            return JsonResponse({"error": "Content too short."}, status=400)

        parser = PlaintextParser.from_string(content, Tokenizer("english"))
        summarizer = LuhnSummarizer()
        summary_sentences = summarizer(parser.document, 3) 
        
        final_summary = "".join([f"• {str(s).strip()}\n\n" for s in summary_sentences])
        file_obj.ai_summary = final_summary
        file_obj.save()
        return JsonResponse({"summary": final_summary})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# =========================================================
# 4. MAGIC LINKS (Secure Sharing)
# =========================================================
@login_required(login_url='login')
def generate_share_link(request, file_id):
    """Create a secure view-only share link with configurable expiry."""
    try:
        file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
        
        # Time limit with unit (seconds/minutes/hours)
        duration = int(request.GET.get('duration', 60))
        unit = request.GET.get('unit', 'minutes')
        
        if unit == 'seconds':
            expiry = timezone.now() + datetime.timedelta(seconds=duration)
        elif unit == 'hours':
            expiry = timezone.now() + datetime.timedelta(hours=duration)
        else:
            expiry = timezone.now() + datetime.timedelta(minutes=duration)
        
        # Password protection
        password = request.GET.get('password', '').strip()
        password_hash = None
        if password:
            import hashlib
            password_hash = hashlib.sha256(password.encode()).hexdigest()

        link = SharedLink.objects.create(
            file_metadata=file_obj,
            expires_at=expiry,
            password_hash=password_hash,
            allow_download=False,  # View-only: no download allowed
        )
        full_url = request.build_absolute_uri(f"/view/s/{link.unique_code}/")
        
        return JsonResponse({
            "share_url": full_url,
            "expires_in": f"{duration} {unit}",
            "filename": file_obj.filename,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

# django_backend/dashboard/views.py (public_viewer_view function check karein)

def public_viewer_view(request, code):
    link_obj = get_object_or_404(SharedLink, unique_code=code)
    
    # Check using the property we added above
    if link_obj.is_expired:
        return HttpResponse("<h1 style='text-align:center;margin-top:100px;'>🚫 Link Expired or Limit Reached</h1>", status=410)

    # View count update karein
    link_obj.current_views += 1
    link_obj.save()

    # Password gate
    requires_password = bool(link_obj.password_hash)
    access_granted = not requires_password
    error = None

    if requires_password:
        import hashlib
        if request.method == 'POST':
            submitted = request.POST.get('password', '')
            submitted_hash = hashlib.sha256(submitted.encode()).hexdigest()
            if submitted_hash == link_obj.password_hash:
                access_granted = True
                request.session[f'link_access_{code}'] = True
            else:
                error = 'Incorrect password. Please try again.'
        elif request.session.get(f'link_access_{code}'):
            access_granted = True

    if access_granted:
        link_obj.current_views += 1
        link_obj.save()

    return render(request, "public_viewer.html", {
        "file": link_obj.file_metadata,
        "link": link_obj,
        "owner": link_obj.file_metadata.owner.username,
        "code": code,
        "requires_password": requires_password,
        "access_granted": access_granted,
        "error": error,
    })

@xframe_options_exempt
def serve_pdf_stream(request, code):
    link_obj = get_object_or_404(SharedLink, unique_code=code)
# dashboard/views.py ke andar serve_pdf_stream function ko update karein


def serve_pdf_stream(request, code):
    """
    Secure Viewer Logic: 
    Backup folder se file ko uthakar browser ko as a Clean Stream bhejta hai.
    """
    link_obj = get_object_or_404(SharedLink, unique_code=code)
    
    if link_obj.is_expired:
        return HttpResponse("<h1>Access Expired</h1>", status=403)
    
    file_meta = link_obj.file_metadata
    # Path setup
    path = os.path.join(settings.MEDIA_ROOT, "backups", file_meta.owner.username, file_meta.filename)
    
    if os.path.exists(path):
        try:
            # 1. FILE KO BINARY MEIN READ KAREIN (RB mode)
            # Hum decryption use nahi karenge kyunki backup file plain hai
            with open(path, "rb") as f:
                pdf_data = f.read()

            # 2. CREATE CLEAN RESPONSE
            response = HttpResponse(pdf_data, content_type='application/pdf')
            
            # Browser ko batayein ki ye PDF hai
            response['Content-Disposition'] = f'inline; filename="{file_meta.filename}"'
            
            # Ye headers browser ko PDF render karne mein help karte hain
            response['Content-Length'] = len(pdf_data)
            response['X-Content-Type-Options'] = 'nosniff'
            
            return response

        except Exception as e:
            return HttpResponse(f"Server Error: {str(e)}", status=500)
            
    return HttpResponse("File missing in local backup storage.", status=404)

# =========================================================
# 5. SELF-HEALING (Cluster Repair)
# =========================================================
# django_backend/dashboard/views.py ke end mein ye function pakka hona chahiye

@login_required(login_url='login')
def repair_cluster_view(request):
    """
    Self-Healing Logic: Missing files ko backup se online nodes par bhejta hai.
    """
    files = FileMetadata.objects.filter(owner=request.user)
    repaired_count = 0

    for f in files:
        path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, f.filename)
        if os.path.exists(path):
            try:
                # File read karein
                with open(path, 'r', encoding='utf-8', errors='ignore') as content_file:
                    file_data = content_file.read()

                # Saare Online Nodes par sync karein
                for node_cfg in settings.STORAGE_NODES:
                    try:
                        with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=0.5) as s:
                            send_msg(s, {
                                "cmd": "WRITE", 
                                "token": "__INTERNAL_REPLICATION__",
                                "username": request.user.username, 
                                "filename": f.filename, 
                                "data": file_data
                            })
                            repaired_count += 1
                    except:
                        continue 
            except:
                continue

    return redirect('/?msg=Cluster Healed: ' + str(repaired_count) + ' replicas synced.')


# =========================================================
# 6. FILE PREVIEW ENGINE
# =========================================================
import base64

@login_required(login_url='login')
def file_preview_view(request, file_id):
    """Serve file content for in-browser preview without download."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    
    if not os.path.exists(path):
        return JsonResponse({"error": "File not found locally."}, status=404)
    
    ext = os.path.splitext(file_obj.filename)[1].lower()
    
    # Log access
    FileAccessLog.objects.create(
        user=request.user, file_metadata=file_obj, action='view',
        ip_address=request.META.get('REMOTE_ADDR'),
        user_agent=request.META.get('HTTP_USER_AGENT', '')[:255],
    )
    file_obj.access_count += 1
    file_obj.last_accessed_by = request.user
    file_obj.last_accessed_at = timezone.now()
    file_obj.save()
    
    try:
        with open(path, 'rb') as f:
            raw = f.read()
        
        # Try decryption
        try:
            from shared.encryption import decrypt
            content = decrypt(raw)
        except Exception:
            content = raw
        
        # PDF preview
        if ext == '.pdf':
            b64 = base64.b64encode(raw).decode('utf-8')
            return JsonResponse({
                'type': 'pdf',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'data': f'data:application/pdf;base64,{b64}',
            })
        
        # Image preview
        elif ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp'):
            mime = {
                '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                '.gif': 'image/gif', '.webp': 'image/webp', '.svg': 'image/svg+xml',
                '.bmp': 'image/bmp',
            }.get(ext, 'image/png')
            b64 = base64.b64encode(raw).decode('utf-8')
            return JsonResponse({
                'type': 'image',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'data': f'data:{mime};base64,{b64}',
            })
        
        # Text / code preview
        elif ext in ('.txt', '.md', '.py', '.js', '.html', '.css', '.json', '.xml',
                     '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.sh',
                     '.bash', '.java', '.c', '.cpp', '.h', '.go', '.rs', '.ts',
                     '.jsx', '.tsx', '.vue', '.sql', '.csv', '.log', '.env',
                     '.dockerfile', '.gitignore', '.readme'):
            text = content.decode('utf-8', errors='replace')
            # Limit preview to first 5000 chars
            truncated = len(text) > 5000
            if truncated:
                text = text[:5000] + '\n\n... [Preview truncated at 5000 chars]'
            return JsonResponse({
                'type': 'text',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'data': text,
                'truncated': truncated,
                'extension': ext,
            })
        
        # Video preview (serve as binary for browser native player)
        elif ext in ('.mp4', '.webm', '.ogg', '.mov'):
            return JsonResponse({
                'type': 'video',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'url': f'/preview-stream/{file_id}/',
            })
        
        # Audio preview
        elif ext in ('.mp3', '.wav', '.ogg', '.flac', '.aac'):
            return JsonResponse({
                'type': 'audio',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'url': f'/preview-stream/{file_id}/',
            })
        
        # DOCX - extract text
        elif ext == '.docx':
            try:
                import zipfile, io
                from xml.etree import ElementTree
                
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    with z.open('word/document.xml') as doc_xml:
                        tree = ElementTree.parse(doc_xml)
                        root = tree.getroot()
                        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
                        paragraphs = []
                        for p in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'):
                            texts = []
                            for t in p.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'):
                                if t.text:
                                    texts.append(t.text)
                            if texts:
                                paragraphs.append(''.join(texts))
                        text = '\n'.join(paragraphs)
                        truncated = len(text) > 5000
                        if truncated:
                            text = text[:5000] + '\n\n... [Preview truncated]'
                        return JsonResponse({
                            'type': 'text',
                            'filename': file_obj.filename,
                            'size': file_obj.size_bytes,
                            'data': text,
                            'truncated': truncated,
                            'extension': ext,
                        })
            except Exception as e:
                return JsonResponse({
                    'type': 'binary',
                    'filename': file_obj.filename,
                    'size': file_obj.size_bytes,
                    'error': f'Could not extract text: {str(e)}',
                })
        
        # Binary fallback
        else:
            return JsonResponse({
                'type': 'binary',
                'filename': file_obj.filename,
                'size': file_obj.size_bytes,
                'message': 'Preview not available for this file type.',
                'extension': ext,
            })
            
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required(login_url='login')
def preview_stream_view(request, file_id):
    """Stream binary file content for video/audio preview."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    
    if not os.path.exists(path):
        return HttpResponse("File not found", status=404)
    
    ext = os.path.splitext(file_obj.filename)[1].lower()
    mime_map = {
        '.mp4': 'video/mp4', '.webm': 'video/webm', '.ogg': 'video/ogg', '.mov': 'video/quicktime',
        '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.flac': 'audio/flac', '.aac': 'audio/aac',
    }
    content_type = mime_map.get(ext, 'application/octet-stream')
    
    try:
        with open(path, 'rb') as f:
            data = f.read()
        response = HttpResponse(data, content_type=content_type)
        response['Content-Disposition'] = f'inline; filename="{file_obj.filename}"'
        response['Content-Length'] = len(data)
        return response
    except Exception:
        return HttpResponse("Error reading file", status=500)


# =========================================================
# 7. ANOMALY DETECTION
# =========================================================
from django_backend.files.models import AnomalyAlert, FileAccessLog
import datetime as dt_lib

@login_required(login_url='login')
def anomaly_detection_view(request):
    """Run anomaly detection on file access patterns."""
    user = request.user
    now = dt_lib.datetime.now()
    alerts = []
    
    # 1. Bulk Download Detection: >20 downloads in last hour
    hour_ago = now - dt_lib.timedelta(hours=1)
    recent_downloads = FileAccessLog.objects.filter(
        user=user, action='download',
        timestamp__gte=hour_ago
    ).count()
    if recent_downloads > 20:
        alert = AnomalyAlert.objects.create(
            user=user, alert_type='bulk_download',
            severity='high',
            description=f'{recent_downloads} files downloaded in the last hour.',
            details={'count': recent_downloads, 'period': '1 hour'}
        )
        alerts.append(alert)
    
    # 2. Unusual Time Access: access between 1am-5am
    current_hour = now.hour
    if 1 <= current_hour <= 5:
        recent_night = FileAccessLog.objects.filter(
            user=user,
            timestamp__gte=now - dt_lib.timedelta(minutes=30)
        ).count()
        if recent_night > 0:
            alert = AnomalyAlert.objects.create(
                user=user, alert_type='unusual_time',
                severity='medium',
                description=f'File access detected during unusual hours ({current_hour}:00).',
                details={'hour': current_hour, 'recent_activity': recent_night}
            )
            alerts.append(alert)
    
    # 3. Rapid Upload Burst: >10 uploads in 5 minutes
    five_min_ago = now - dt_lib.timedelta(minutes=5)
    recent_uploads = FileAccessLog.objects.filter(
        user=user, action='upload',
        timestamp__gte=five_min_ago
    ).count()
    if recent_uploads > 10:
        alert = AnomalyAlert.objects.create(
            user=user, alert_type='rapid_upload',
            severity='medium',
            description=f'{recent_uploads} files uploaded in 5 minutes.',
            details={'count': recent_uploads}
        )
        alerts.append(alert)
    
    # 4. Get existing unresolved alerts
    existing_alerts = AnomalyAlert.objects.filter(
        user=user, is_resolved=False
    )[:20]
    
    # Security score (100 = perfect, deductions for anomalies)
    security_score = 100
    for a in existing_alerts:
        if a.severity == 'critical': security_score -= 25
        elif a.severity == 'high': security_score -= 15
        elif a.severity == 'medium': security_score -= 8
        elif a.severity == 'low': security_score -= 3
    security_score = max(0, security_score)
    
    return JsonResponse({
        'new_alerts': len(alerts),
        'total_unresolved': existing_alerts.count(),
        'security_score': security_score,
        'alerts': [{
            'id': a.id,
            'type': a.alert_type,
            'severity': a.severity,
            'description': a.description,
            'created_at': a.created_at.isoformat(),
        } for a in existing_alerts]
    })


@login_required(login_url='login')
def resolve_anomaly_view(request, alert_id):
    """Mark an anomaly alert as resolved."""
    alert = get_object_or_404(AnomalyAlert, id=alert_id, user=request.user)
    alert.is_resolved = True
    alert.resolved_at = timezone.now()
    alert.save()
    return JsonResponse({'status': 'resolved'})


# =========================================================
# 8. AI AUTO-TAGGING
# =========================================================

@login_required(login_url='login')
def auto_tag_file(request, file_id):
    """Auto-generate tags and folder suggestions for a file."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    
    if not os.path.exists(path):
        return JsonResponse({"error": "File not found locally."}, status=404)
    
    # Read content for analysis
    content = ''
    ext = os.path.splitext(file_obj.filename)[1].lower()
    
    try:
        with open(path, 'rb') as f:
            raw = f.read()
        
        # PDF extraction
        if ext == '.pdf':
            try:
                import PyPDF2
                reader = PyPDF2.PdfReader(path)
                for page in reader.pages[:5]:  # First 5 pages
                    content += page.extract_text() or ''
            except Exception:
                pass
        
        # Text files
        elif ext in ('.txt', '.md', '.py', '.js', '.html', '.css', '.json', '.csv', '.log'):
            content = raw.decode('utf-8', errors='ignore')[:5000]
        
        # DOCX
        elif ext == '.docx':
            try:
                import zipfile, io
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    with z.open('word/document.xml') as doc_xml:
                        from xml.etree import ElementTree
                        tree = ElementTree.parse(doc_xml)
                        for t in tree.getroot().iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'):
                            if t.text:
                                content += t.text
            except Exception:
                pass
    except Exception:
        pass
    
    # Filename-based tags
    tags = set()
    fname_lower = file_obj.filename.lower()
    
    filename_keywords = {
        'invoice': 'invoice', 'receipt': 'receipt', 'resume': 'resume', 'cv': 'resume',
        'report': 'report', 'contract': 'contract', 'agreement': 'agreement',
        'presentation': 'presentation', 'slides': 'presentation',
        'budget': 'financial', 'finance': 'financial', 'tax': 'financial',
        'photo': 'image', 'screenshot': 'image', 'image': 'image',
        'video': 'video', 'movie': 'video',
        'backup': 'backup', 'archive': 'archive',
        'config': 'configuration', 'settings': 'configuration',
        'readme': 'documentation', 'doc': 'documentation',
        'test': 'testing', 'spec': 'specification',
        'deploy': 'deployment', 'release': 'release',
    }
    for keyword, tag in filename_keywords.items():
        if keyword in fname_lower:
            tags.add(tag)
    
    # Content-based tags (keyword frequency)
    if content:
        content_lower = content.lower()
        content_keywords = {
            'invoice': 'invoice', 'billing': 'billing', 'payment': 'payment',
            'contract': 'contract', 'agreement': 'legal', 'terms': 'legal',
            'confidential': 'confidential', 'secret': 'confidential',
            'urgent': 'urgent', 'deadline': 'deadline', 'asap': 'urgent',
            'meeting': 'meeting', 'minutes': 'meeting',
            'proposal': 'proposal', 'pitch': 'proposal',
            'salary': 'hr', 'employee': 'hr', 'onboarding': 'hr',
            'database': 'technical', 'server': 'technical', 'api': 'technical',
            'algorithm': 'technical', 'debug': 'technical',
            'marketing': 'marketing', 'campaign': 'marketing', 'brand': 'marketing',
            'budget': 'financial', 'revenue': 'financial', 'profit': 'financial',
        }
        for keyword, tag in content_keywords.items():
            if keyword in content_lower:
                tags.add(tag)
    
    # Extension-based category
    ext_categories = {
        '.pdf': 'document', '.docx': 'document', '.doc': 'document',
        '.xlsx': 'spreadsheet', '.csv': 'spreadsheet',
        '.pptx': 'presentation', '.ppt': 'presentation',
        '.py': 'code', '.js': 'code', '.html': 'code', '.css': 'code',
        '.json': 'code', '.xml': 'code', '.java': 'code', '.go': 'code',
        '.png': 'image', '.jpg': 'image', '.jpeg': 'image', '.gif': 'image',
        '.mp4': 'video', '.mov': 'video', '.avi': 'video',
        '.mp3': 'audio', '.wav': 'audio',
        '.zip': 'archive', '.tar': 'archive', '.gz': 'archive',
    }
    if ext in ext_categories:
        tags.add(ext_categories[ext])
    
    # Save tags
    file_obj.ai_tags = ','.join(sorted(tags))
    
    # AI Folder suggestion
    folder_map = {
        'invoice': '/Finance/Invoices', 'receipt': '/Finance/Receipts',
        'financial': '/Finance', 'billing': '/Finance', 'payment': '/Finance',
        'resume': '/HR/Resumes', 'hr': '/HR',
        'contract': '/Legal/Contracts', 'legal': '/Legal',
        'image': '/Media/Images', 'video': '/Media/Videos', 'audio': '/Media/Audio',
        'code': '/Development', 'technical': '/Development',
        'document': '/Documents', 'presentation': '/Documents/Presentations',
        'spreadsheet': '/Documents/Spreadsheets',
        'archive': '/Archive', 'backup': '/Archive/Backups',
        'meeting': '/Meetings', 'proposal': '/Proposals',
        'marketing': '/Marketing', 'confidential': '/Confidential',
        'configuration': '/Config', 'documentation': '/Docs',
    }
    suggested = '/Uncategorized'
    for tag in tags:
        if tag in folder_map:
            suggested = folder_map[tag]
            break
    file_obj.suggested_folder = suggested
    file_obj.save()
    
    return JsonResponse({
        'tags': sorted(tags),
        'suggested_folder': suggested,
        'content_length': len(content),
    })


# =========================================================
# 9. FILE ACCESS HEATMAP
# =========================================================

@login_required(login_url='login')
def file_access_heatmap(request):
    """Return file access data for heatmap visualization."""
    user_files = FileMetadata.objects.filter(owner=request.user)
    
    # Access frequency per file
    file_access = []
    for f in user_files[:50]:
        logs = FileAccessLog.objects.filter(user=request.user, file_metadata=f)
        total_accesses = logs.count()
        recent_accesses = logs.filter(
            timestamp__gte=timezone.now() - dt_lib.timedelta(days=7)
        ).count()
        file_access.append({
            'filename': f.filename,
            'total_accesses': total_accesses,
            'recent_accesses': recent_accesses,
            'last_accessed': f.last_accessed_at.isoformat() if f.last_accessed_at else None,
            'size_bytes': f.size_bytes,
        })
    
    # Hourly access pattern (last 7 days)
    hourly_pattern = [0] * 24
    week_ago = timezone.now() - dt_lib.timedelta(days=7)
    for log in FileAccessLog.objects.filter(user=request.user, timestamp__gte=week_ago):
        hourly_pattern[log.timestamp.hour] += 1
    
    # Day-of-week pattern
    daily_pattern = [0] * 7
    for log in FileAccessLog.objects.filter(user=request.user, timestamp__gte=week_ago):
        daily_pattern[log.timestamp.weekday()] += 1
    
    # Predictive storage: simple linear regression on daily growth
    daily_sizes = []
    for i in range(30):
        day = timezone.now().date() - dt_lib.timedelta(days=i)
        day_start = dt_lib.datetime.combine(day, dt_lib.time.min)
        day_end = day_start + dt_lib.timedelta(days=1)
        day_files = FileMetadata.objects.filter(
            owner=request.user,
            last_updated__range=(day_start, day_end)
        )
        total = sum(f.size_bytes for f in day_files)
        daily_sizes.append({'date': day.isoformat(), 'size_bytes': total})
    daily_sizes.reverse()
    
    # Simple prediction: average daily growth * 30 days
    if len(daily_sizes) >= 7:
        recent_avg = sum(d['size_bytes'] for d in daily_sizes[-7:]) / 7
        predicted_30d = recent_avg * 30
    else:
        predicted_30d = 0
    
    total_current = sum(f.size_bytes for f in user_files)
    limit_bytes = getattr(settings, 'USER_STORAGE_LIMIT_MB', 500) * 1024 * 1024
    days_until_full = None
    if predicted_30d > 0:
        remaining = limit_bytes - total_current
        daily_growth = predicted_30d / 30
        if daily_growth > 0:
            days_until_full = int(remaining / daily_growth)
    
    return JsonResponse({
        'file_access': sorted(file_access, key=lambda x: x['total_accesses'], reverse=True),
        'hourly_pattern': hourly_pattern,
        'daily_pattern': daily_pattern,
        'predictive': {
            'daily_sizes': daily_sizes[-14:],
            'predicted_30d_bytes': int(predicted_30d),
            'days_until_full': days_until_full,
            'current_usage_bytes': total_current,
            'limit_bytes': limit_bytes,
        }
    })


# =========================================================
# 10. RBAC MANAGEMENT
# =========================================================
from django_backend.files.models import RBACPolicy

@login_required(login_url='login')
def rbac_policies_view(request):
    """List and manage RBAC policies."""
    policies = RBACPolicy.objects.filter(user=request.user)
    all_users = User.objects.exclude(id=request.user.id).values('id', 'username')
    
    return JsonResponse({
        'policies': [{
            'id': p.id,
            'role': p.role,
            'resource_pattern': p.resource_pattern,
            'can_upload': p.can_upload,
            'can_download': p.can_download,
            'can_delete': p.can_delete,
            'can_share': p.can_share,
            'can_admin': p.can_admin,
            'created_at': p.created_at.isoformat(),
        } for p in policies],
        'available_users': list(all_users),
    })


@login_required(login_url='login')
def create_rbac_policy(request):
    """Create a new RBAC policy."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    
    user_id = request.POST.get('user_id')
    role = request.POST.get('role', 'viewer')
    resource = request.POST.get('resource_pattern', '*')
    
    try:
        target_user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)
    
    role_permissions = {
        'admin': {'upload': True, 'download': True, 'delete': True, 'share': True, 'admin': True},
        'editor': {'upload': True, 'download': True, 'delete': False, 'share': True, 'admin': False},
        'viewer': {'upload': False, 'download': True, 'delete': False, 'share': False, 'admin': False},
        'auditor': {'upload': False, 'download': True, 'delete': False, 'share': False, 'admin': False},
    }
    perms = role_permissions.get(role, role_permissions['viewer'])
    
    policy, created = RBACPolicy.objects.update_or_create(
        user=target_user, resource_pattern=resource,
        defaults={
            'role': role,
            'can_upload': perms['upload'],
            'can_download': perms['download'],
            'can_delete': perms['delete'],
            'can_share': perms['share'],
            'can_admin': perms['admin'],
            'granted_by': request.user,
        }
    )
    
    return JsonResponse({
        'status': 'created' if created else 'updated',
        'policy_id': policy.id,
    })


# =========================================================
# 11. SMART FILE ORGANIZATION
# =========================================================

@login_required(login_url='login')
def smart_organize_view(request):
    """AI-powered file organization suggestions."""
    user_files = FileMetadata.objects.filter(owner=request.user)
    
    suggestions = []
    folder_groups = {}
    
    for f in user_files:
        # Auto-tag if not done
        if not f.ai_tags:
            # Quick filename-based tagging
            tags = set()
            fname = f.filename.lower()
            quick_tags = {
                'invoice': 'invoice', 'resume': 'resume', 'report': 'report',
                'contract': 'contract', 'photo': 'image', 'screenshot': 'image',
                'video': 'video', 'backup': 'backup', 'config': 'config',
            }
            for kw, tag in quick_tags.items():
                if kw in fname:
                    tags.add(tag)
            
            ext = f.file_extension
            ext_map = {'.pdf': 'document', '.docx': 'document', '.xlsx': 'spreadsheet',
                       '.png': 'image', '.jpg': 'image', '.mp4': 'video', '.py': 'code'}
            if ext in ext_map:
                tags.add(ext_map[ext])
            
            f.ai_tags = ','.join(tags) if tags else 'uncategorized'
            
            # Suggest folder
            folder_suggestions = {
                'invoice': '/Finance/Invoices', 'resume': '/HR/Resumes',
                'report': '/Reports', 'contract': '/Legal/Contracts',
                'image': '/Media/Images', 'video': '/Media/Videos',
                'code': '/Development', 'document': '/Documents',
                'spreadsheet': '/Documents/Spreadsheets',
                'backup': '/Archive/Backups', 'config': '/Config',
            }
            for tag in tags:
                if tag in folder_suggestions:
                    f.suggested_folder = folder_suggestions[tag]
                    break
            if not f.suggested_folder:
                f.suggested_folder = '/Uncategorized'
            
            f.save()
        
        # Group by suggested folder
        folder = f.suggested_folder or '/Uncategorized'
        if folder not in folder_groups:
            folder_groups[folder] = []
        folder_groups[folder].append(f.filename)
    
    # Create suggestions
    for folder, files in folder_groups.items():
        if len(files) > 1:  # Only suggest if there are multiple files
            suggestions.append({
                'folder': folder,
                'files': files,
                'count': len(files),
                'action': 'move',
            })
    
    return JsonResponse({
        'suggestions': suggestions,
        'total_files': user_files.count(),
        'folders': list(folder_groups.keys()),
    })


# =========================================================
# 12. DISASTER RECOVERY SIMULATOR
# =========================================================
from django_backend.files.models import DisasterRecoveryTest
import time

@login_required(login_url='login')
def disaster_recovery_view(request):
    """Simulate disaster recovery scenarios."""
    if request.method == 'GET':
        # List past tests
        tests = DisasterRecoveryTest.objects.filter(user=request.user)[:10]
        return JsonResponse({
            'tests': [{
                'id': t.id,
                'type': t.test_type,
                'status': t.status,
                'nodes_affected': t.nodes_affected,
                'results': t.results,
                'started_at': t.started_at.isoformat(),
                'completed_at': t.completed_at.isoformat() if t.completed_at else None,
                'duration_seconds': t.duration_seconds,
                'files_recovered': t.files_recovered,
                'files_lost': t.files_lost,
            } for t in tests]
        })
    
    # POST: Run a test
    test_type = request.POST.get('test_type', 'node_failure')
    target_node = request.POST.get('target_node', 'node1')
    
    test = DisasterRecoveryTest.objects.create(
        user=request.user,
        test_type=test_type,
        status='running',
        nodes_affected=[target_node],
    )
    
    user_files = FileMetadata.objects.filter(owner=request.user)
    results = {
        'nodes_checked': [],
        'files_verified': 0,
        'files_repaired': 0,
        'replicas_found': 0,
        'replicas_missing': 0,
        'test_details': [],
    }
    
    start_time = time.time()
    
    # Simulate node failure check
    for node_cfg in settings.STORAGE_NODES:
        node_id = node_cfg['id']
        is_target = (node_id == target_node)
        
        node_result = {
            'node': node_id,
            'status': 'simulated_offline' if is_target else 'online',
            'files_checked': 0,
            'files_available': 0,
        }
        
        if not is_target:
            # Check if files exist on other nodes
            try:
                with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=2) as s:
                    send_msg(s, {
                        'cmd': 'LIST',
                        'token': '__DISASTER_RECOVERY_TEST__',
                        'username': request.user.username,
                    })
                    resp = recv_msg(s)
                    if resp.get('status') == 'OK':
                        node_files = resp.get('files', [])
                        node_result['files_checked'] = len(user_files)
                        node_result['files_available'] = len(node_files)
                        results['files_verified'] += len(user_files)
                        results['replicas_found'] += len(node_files)
            except Exception as e:
                node_result['status'] = 'unreachable'
                results['replicas_missing'] += len(user_files)
            
            # Try to repair from backup
            for f in user_files:
                backup_path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, f.filename)
                if os.path.exists(backup_path):
                    try:
                        with open(backup_path, 'r', encoding='utf-8', errors='ignore') as fh:
                            file_data = fh.read()
                        with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=1) as s:
                            send_msg(s, {
                                'cmd': 'WRITE',
                                'token': '__DISASTER_RECOVERY_TEST__',
                                'username': request.user.username,
                                'filename': f.filename,
                                'data': file_data,
                            })
                            results['files_repaired'] += 1
                    except Exception:
                        pass
        
        results['test_details'].append(node_result)
    
    duration = time.time() - start_time
    
    test.status = 'completed'
    test.results = results
    test.files_recovered = results['files_repaired']
    test.files_lost = max(0, results['replicas_missing'] - results['files_repaired'])
    test.duration_seconds = round(duration, 2)
    test.completed_at = timezone.now()
    test.save()
    
    return JsonResponse({
        'test_id': test.id,
        'status': 'completed',
        'results': results,
        'duration_seconds': round(duration, 2),
        'recovery_score': min(100, int((results['files_repaired'] / max(1, len(user_files))) * 100)),
    })


# =========================================================
# 13. DIGITAL SIGNATURE
# =========================================================
import hashlib

@login_required(login_url='login')
def sign_file_view(request, file_id):
    """Digitally sign a file."""
    file_obj = get_object_or_404(FileMetadata, id=file_id, owner=request.user)
    path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username, file_obj.filename)
    
    if not os.path.exists(path):
        return JsonResponse({"error": "File not found"}, status=404)
    
    # Create signature hash from file content + user + timestamp
    with open(path, 'rb') as f:
        content = f.read()
    
    timestamp_str = timezone.now().isoformat()
    signature_input = f"{request.user.username}:{file_obj.filename}:{timestamp_str}:{len(content)}"
    signature = hashlib.sha256(signature_input.encode()).hexdigest()
    
    file_obj.signed_by = request.user
    file_obj.signature_hash = signature
    file_obj.signed_at = timezone.now()
    file_obj.save()
    
    # Log event
    FileEvent.objects.create(
        user=request.user,
        filename=file_obj.filename,
        event_type='upload',
        details={'action': 'sign', 'signature': signature[:16] + '...'}
    )
    
    return JsonResponse({
        'signature': signature,
        'signed_by': request.user.username,
        'signed_at': file_obj.signed_at.isoformat(),
        'verified': True,
    })


# =========================================================
# 14. STORAGE ANALYTICS API
# =========================================================
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.response import Response

@api_view(['GET'])
@authentication_classes([SessionAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def storage_analytics_api(request):
    """Return detailed storage analytics as JSON."""
    from collections import Counter
    from datetime import timedelta
    from django.utils import timezone
    from django_backend.files.models import FileEvent

    user_files = FileMetadata.objects.filter(owner=request.user)

    # File type breakdown
    type_counter = Counter()
    type_sizes = {}
    for f in user_files:
        ext = f.file_extension or '(no ext)'
        type_counter[ext] += 1
        type_sizes[ext] = type_sizes.get(ext, 0) + f.size_bytes

    # Size distribution (small: <1MB, medium: 1-10MB, large: 10-100MB, huge: >100MB)
    size_buckets = {'< 1 MB': 0, '1-10 MB': 0, '10-100 MB': 0, '> 100 MB': 0}
    for f in user_files:
        mb = f.size_bytes / (1024*1024)
        if mb < 1: size_buckets['< 1 MB'] += 1
        elif mb < 10: size_buckets['1-10 MB'] += 1
        elif mb < 100: size_buckets['10-100 MB'] += 1
        else: size_buckets['> 100 MB'] += 1

    # Activity over last 7 days (use naive datetimes since USE_TZ=False)
    import datetime as dt
    now = dt.datetime.now()
    activity = []
    for i in range(7):
        day = (now - timedelta(days=6-i)).date()
        day_start = dt.datetime.combine(day, dt.time.min)
        day_end = day_start + timedelta(days=1)
        uploads = FileEvent.objects.filter(user=request.user, event_type='upload', timestamp__range=(day_start, day_end)).count()
        downloads = FileEvent.objects.filter(user=request.user, event_type='download', timestamp__range=(day_start, day_end)).count()
        activity.append({'date': day.isoformat(), 'uploads': uploads, 'downloads': downloads})

    # Top files by size
    top_files = list(user_files.order_by('-size_bytes')[:5].values('filename', 'size_bytes', 'version'))

    return Response({
        'total_files': user_files.count(),
        'total_size_bytes': sum(f.size_bytes for f in user_files),
        'by_type': [{'type': t, 'count': type_counter[t], 'size_bytes': type_sizes[t]} for t in type_counter],
        'by_size_bucket': size_buckets,
        'activity': activity,
        'top_files': top_files,
        'starred_count': user_files.filter(is_starred=True).count(),
        'expiring_soon': user_files.filter(expires_at__isnull=False, expires_at__lte=now + timedelta(days=7)).count(),
    })