# shared/encryption.py (Recommended Update)

import os
import base64
import logging

logger = logging.getLogger(__name__)

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
    _CRYPTO_AVAILABLE = True
except ImportError:
    _CRYPTO_AVAILABLE = False
    AESGCM = None  # type: ignore

def _load_key() -> bytes:
    # 1. Environment se key lo
    raw = os.environ.get("STORAGE_ENCRYPTION_KEY")
    if raw:
        try:
            return base64.b64decode(raw)
        except Exception:
            logger.error("Invalid Base64 in STORAGE_ENCRYPTION_KEY")
    
    # 2. Agar environment mein nahi hai, to ek default key use karo (Dev mode)
    # Ye 32-byte ki dummy key hai taaki encryption hamesha kaam kare
    return b'this_is_a_32_byte_secret_key_123' 

_KEY = _load_key()

def encrypt(plaintext: bytes) -> bytes:
    if not _CRYPTO_AVAILABLE:
        return plaintext
    try:
        aesgcm = AESGCM(_KEY)
        nonce = os.urandom(12)
        ct = aesgcm.encrypt(nonce, plaintext, None)
        return nonce + ct
    except Exception as e:
        logger.error(f"Encryption error: {e}")
        return plaintext

def decrypt(ciphertext: bytes) -> bytes:
    if not _CRYPTO_AVAILABLE:
        return ciphertext
    try:
        aesgcm = AESGCM(_KEY)
        nonce = ciphertext[:12]
        ct = ciphertext[12:]
        return aesgcm.decrypt(nonce, ct, None)
    except Exception:
        # Agar decryption fail ho (wrong key ya non-encrypted file)
        # To original data wapas kar do
        return ciphertext

def generate_key_b64() -> str:
    return base64.b64encode(os.urandom(32)).decode()