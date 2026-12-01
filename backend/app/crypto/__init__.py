"""
Cryptography Module for SecureVault

This module implements:
1. Symmetric encryption algorithms (Assignment 1):
   - AES-256-CBC: Advanced Encryption Standard with 256-bit key in CBC mode
   - DES-CBC: Data Encryption Standard in CBC mode
   - RC4 (ARC4): Rivest Cipher 4, a stream cipher
   Unified interface via `CryptoEngine`.
2. Asymmetric key distribution (Assignment 2):
   - `rsa_cipher`: RSA-2048-OAEP (SHA-256) & AES-256-CBC+HMAC private key wrapping
3. PDF Digital Signatures (Assignment 3):
   - `der`: ASN.1 DER encoder & parser
   - `rsa_sign`: RSASSA-PKCS1-v1_5 + SHA-256 signing & verification
   - `x509_selfsigned`: X.509 v3 self-signed certificate builder & parser
   - `pdf_signer` / `pdf_verifier`: ISO 32000 CMS/PKCS#7 (adbe.pkcs7.detached) PDF signing & verification
"""
from app.crypto.engine import CryptoEngine

__all__ = ["CryptoEngine"]
