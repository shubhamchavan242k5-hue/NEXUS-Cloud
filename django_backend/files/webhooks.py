"""
Webhook notification dispatcher.

Sends POST requests to registered webhook URLs when file events occur.
"""
import hashlib
import hmac
import json
import logging
import threading
import requests
from django.utils import timezone

logger = logging.getLogger(__name__)


def dispatch_webhook(user, event_type: str, payload: dict):
    """
    Send webhook notifications for a file event.
    Runs in a background thread to avoid blocking the request.
    """
    from django_backend.files.models import Webhook

    webhooks = Webhook.objects.filter(user=user, is_active=True)
    for wh in webhooks:
        if not wh.should_trigger(event_type):
            continue

        def _send(wh, event_type, payload):
            try:
                body = json.dumps({
                    'event': event_type,
                    'timestamp': timezone.now().isoformat(),
                    'user': user.username,
                    **payload,
                })

                headers = {
                    'Content-Type': 'application/json',
                    'X-Nexus-Event': event_type,
                    'X-Nexus-Delivery': hashlib.sha256(body.encode()).hexdigest()[:16],
                }

                # Sign with HMAC if secret is set
                if wh.secret:
                    signature = hmac.new(
                        wh.secret.encode(), body.encode(), hashlib.sha256
                    ).hexdigest()
                    headers['X-Nexus-Signature'] = f'sha256={signature}'

                resp = requests.post(wh.url, data=body, headers=headers, timeout=5)

                if resp.status_code < 300:
                    wh.last_triggered = timezone.now()
                    wh.failure_count = 0
                else:
                    wh.failure_count += 1
                    logger.warning(f"Webhook {wh.id} returned {resp.status_code}")

                wh.save()
            except Exception as e:
                wh.failure_count += 1
                wh.save()
                logger.warning(f"Webhook {wh.id} failed: {e}")

        threading.Thread(target=_send, args=(wh, event_type, payload), daemon=True).start()


def notify_upload(user, filename: str, size_bytes: int, node: str):
    dispatch_webhook(user, 'upload', {
        'filename': filename,
        'size_bytes': size_bytes,
        'node': node,
    })


def notify_download(user, filename: str, node: str):
    dispatch_webhook(user, 'download', {
        'filename': filename,
        'node': node,
    })


def notify_delete(user, filename: str):
    dispatch_webhook(user, 'delete', {
        'filename': filename,
    })


def notify_share(user, filename: str, share_url: str, expires_at: str):
    dispatch_webhook(user, 'share', {
        'filename': filename,
        'share_url': share_url,
        'expires_at': expires_at,
    })
