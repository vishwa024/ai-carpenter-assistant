"""Server and Webhook Layer for AI Carpenter Assistant.

Implements a robust HTTP server using Python's built-in ThreadingHTTPServer:
- WhatsApp Web direct access redirects (/whatsapp, /whatsapp/chat/<phone>)
- In-memory message deduplication with thread-safe locking
- Immediate 200 OK acknowledgment and asynchronous background AI generation
- REST endpoints for the Workshop Dashboard (/carpenter) and Customer Simulator (/simulator)
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import http.server
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any, Deque, Dict, Optional, Set, Tuple
import urllib.parse

from app.agent import carpenter_agent
from app.config import config
from app.crm import crm, sanitize_phone
from app.database import db
from app.pricing import pricing_engine
from app.state_machine import state_machine
from app.appointments import appointment_engine
from app.growth import growth_engine
from app.flows import FurnitureFlowRegistry
from app.whatsapp import whatsapp_channel, WHATSAPP_WEB_URL
from app.materials_knowledge import MATERIALS_KB, explain_material, compare_materials, format_three_tier_message
from app.security import (
    hash_password, verify_password, create_admin_session,
    validate_admin_session, revoke_admin_session,
    public_api_limiter, simulation_limiter
)

# Ensure UTF-8 output on Windows consoles to prevent cp1252 charmap encoding errors
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Configure root logger
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("carpenter.web")

BASE_DIR = Path(__file__).resolve().parent


class Deduplicator:
    """Thread-safe message deduplicator with TTL cleanup."""

    def __init__(self, ttl_seconds: float = 3600.0) -> None:
        self.ttl = ttl_seconds
        self._processed: Dict[str, float] = {}
        self._lock = threading.Lock()

    def is_duplicate(self, message_id: str) -> bool:
        """Check if message_id has already been processed and mark it as seen."""
        if not message_id:
            return False
        now = time.time()
        with self._lock:
            # Periodic prune of stale IDs
            if len(self._processed) > 1000:
                self._processed = {
                    mid: ts for mid, ts in self._processed.items() if now - ts < self.ttl
                }

            if message_id in self._processed:
                return True
            self._processed[message_id] = now
            return False


class AuditLogStore:
    """Thread-safe event log store for agent and webhook activity."""

    def __init__(self, max_records: int = 200) -> None:
        self.logs: Deque[Dict[str, Any]] = collections.deque(maxlen=max_records)
        self._lock = threading.Lock()

    def log(self, category: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        record = {
            "timestamp": time.time(),
            "time_str": time.strftime("%H:%M:%S", time.localtime()),
            "category": category,
            "message": message,
            "details": details or {},
        }
        with self._lock:
            self.logs.append(record)

    def get_recent(self, limit: int = 100) -> list[Dict[str, Any]]:
        with self._lock:
            return list(self.logs)[-limit:]


# Global runtime singletons
deduplicator = Deduplicator()
audit_logs = AuditLogStore()


def verify_hmac_signature(raw_body: bytes, signature_header: Optional[str], app_secret: str) -> bool:
    """Verify incoming X-Hub-Signature-256 header against computed HMAC SHA-256."""
    if not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False

    received_sig = signature_header[7:].strip()
    computed_sig = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(received_sig, computed_sig)


def async_process_and_reply(
    sender_phone: str,
    message_text: str,
    customer_name: Optional[str] = None,
    media_info: Optional[Dict[str, Any]] = None,
    message_id: Optional[str] = None,
) -> None:
    """Background worker to invoke Carpenter Agent and dispatch response."""
    try:
        audit_logs.log(
            "AGENT_START",
            f"Generating carpenter response for customer: {sender_phone}",
            {"message_id": message_id, "text": message_text},
        )

        agent_result = carpenter_agent.process_message(
            sender_phone=sender_phone,
            message_text=message_text,
            customer_name=customer_name,
            media_info=media_info,
        )

        reply_text = agent_result["response_text"]
        audit_logs.log(
            "AGENT_COMPLETE",
            f"Crafted response in {agent_result['latency_ms']}ms via {agent_result['source']}",
            {"reply": reply_text},
        )

        # Dispatch via Outbound Messaging Bridge
        dispatch_res = whatsapp_channel.send_message(sender_phone, reply_text)
        audit_logs.log(
            "OUTBOUND_DISPATCH",
            f"Sent reply to {sender_phone}",
            {"status": dispatch_res.get("status", "sent")},
        )
    except Exception as ex:
        logger.error(f"Error in async_process_and_reply: {ex}", exc_info=True)
        audit_logs.log("ERROR", f"Agent processing failed: {ex}")


class CarpenterRequestHandler(http.server.BaseHTTPRequestHandler):
    """HTTP Request Handler for WhatsApp Webhook and Workshop Web UI."""

    server_version = "CarpenterAssistant/1.0"

    def _is_admin_authenticated(self, payload: Optional[Dict[str, Any]] = None) -> bool:
        """Verify admin credentials using session tokens or password verification."""
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            if validate_admin_session(token):
                return True
            if verify_password(token, getattr(config, "ADMIN_PASSWORD_HASH", "")) or verify_password(token, config.ADMIN_PASSWORD):
                return True

        cookie_header = self.headers.get("Cookie", "")
        for part in cookie_header.split(";"):
            part = part.strip()
            if part.startswith("admin_token="):
                tok = part.split("=", 1)[1].strip()
                if validate_admin_session(tok):
                    return True
            if part.startswith("admin_session="):
                pwd = part.split("=", 1)[1].strip()
                if verify_password(pwd, getattr(config, "ADMIN_PASSWORD_HASH", "")) or verify_password(pwd, config.ADMIN_PASSWORD):
                    return True

        admin_key = self.headers.get("X-Admin-Key", "")
        if admin_key and (verify_password(admin_key, getattr(config, "ADMIN_PASSWORD_HASH", "")) or verify_password(admin_key, config.ADMIN_PASSWORD)):
            return True

        if payload and isinstance(payload, dict):
            p_val = payload.get("admin_key") or payload.get("password")
            if p_val and (verify_password(str(p_val), getattr(config, "ADMIN_PASSWORD_HASH", "")) or verify_password(str(p_val), config.ADMIN_PASSWORD)):
                return True

        return False

    def _send_json(self, status_code: int, data: Any) -> None:
        """Send JSON response with appropriate headers."""
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Hub-Signature-256")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status_code: int, text: str, content_type: str = "text/plain") -> None:
        """Send plain text or challenge response."""
        body = text.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, file_path: Path, content_type: str = "text/html") -> None:
        """Serve a static HTML or asset file from disk."""
        if not file_path.is_file():
            self._send_text(404, f"File not found: {file_path.name}")
            return
        try:
            content = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as e:
            self._send_text(500, f"Error reading file: {e}")

    def do_OPTIONS(self) -> None:
        """Handle CORS pre-flight requests."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Hub-Signature-256")
        self.end_headers()

    def do_GET(self) -> None:
        """Handle incoming GET requests."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query_params = urllib.parse.parse_qs(parsed.query)

        # 1. Meta WhatsApp Webhook Handshake Verification
        if path == "/webhook/whatsapp":
            mode = query_params.get("hub.mode", [""])[0]
            verify_token = query_params.get("hub.verify_token", [""])[0]
            challenge = query_params.get("hub.challenge", [""])[0]

            # If opened directly in browser without Meta handshake query parameters:
            if not mode and not verify_token:
                info_html = """<!DOCTYPE html>
<html>
<head><title>WhatsApp Webhook Endpoint</title><style>body{font-family:sans-serif;padding:30px;background:#0f172a;color:#f8fafc;line-height:1.6;}a{color:#38bdf8;text-decoration:none;font-weight:bold;}a:hover{text-decoration:underline;}code{background:#1e293b;padding:2px 6px;border-radius:4px;color:#4ade80;}</style></head>
<body>
  <h2>🪵 Heritage Woodworks — WhatsApp Webhook Endpoint</h2>
  <p>This URL (<code>/webhook/whatsapp</code>) is the backend API receiver for Meta WhatsApp Cloud API webhooks.</p>
  <p>Status: <strong>Active & Listening</strong></p>
  <ul>
    <li><a href="/simulator">📱 WhatsApp Customer Simulator (/simulator)</a> — Test real-time chats as a customer</li>
    <li><a href="/carpenter">🪚 Workshop Console & Dashboard (/carpenter)</a> — View live customer leads and audit logs</li>
  </ul>
</body>
</html>"""
                self._send_text(200, info_html, content_type="text/html")
                return

            logger.info(
                f"[WEBHOOK HANDSHAKE] mode={mode} token={verify_token} challenge={challenge[:10]}..."
            )

            if mode == "subscribe" and verify_token == config.WHATSAPP_VERIFY_TOKEN:
                audit_logs.log("WEBHOOK_VERIFY", "Meta webhook challenge successfully verified.")
                # Respond with raw challenge string and 200 OK
                self._send_text(200, challenge, content_type="text/plain")
                return
            else:
                audit_logs.log(
                    "WEBHOOK_VERIFY_FAIL",
                    f"Verification failed. Provided token: {verify_token}, expected: {config.WHATSAPP_VERIFY_TOKEN}",
                )
                self._send_text(403, "Verification token mismatch or invalid mode.")
                return

        # 2. WhatsApp Web Direct Access Routes
        if path == "/whatsapp":
            # Redirect to WhatsApp Web in the browser
            self.send_response(302)
            self.send_header("Location", WHATSAPP_WEB_URL)
            self.end_headers()
            return

        if path.startswith("/whatsapp/chat/"):
            # Redirect to a wa.me deep link for a specific phone number.
            # Optional ?text=... pre-fills the message box in WhatsApp Web.
            phone = path.split("/whatsapp/chat/")[1].strip()
            if phone:
                prefill = query_params.get("text", [""])[0]
                deep_link = whatsapp_channel.get_chat_deep_link(phone, prefill_text=prefill)
                self.send_response(302)
                self.send_header("Location", deep_link)
                self.end_headers()
                return

        # 2. Web UI Routes
        if path in ["/", "/simulator"]:
            self._serve_file(BASE_DIR / "simulator.html")
            return
        elif path == "/carpenter":
            self._serve_file(BASE_DIR / "carpenter.html")
            return

        # 3. REST API Routes
        if path == "/api/crm/customers":
            query = query_params.get("q", [""])[0] or None
            locality = query_params.get("locality", [""])[0] or None
            lead_status = query_params.get("lead_status", [""])[0] or None
            lead_source = query_params.get("lead_source", [""])[0] or None
            sort_by = query_params.get("sort_by", ["updated_at"])[0]
            ascending = query_params.get("ascending", ["false"])[0].lower() in ("true", "1")
            limit = int(query_params.get("limit", [100])[0])
            offset = int(query_params.get("offset", [0])[0])

            customers = crm.list_customers(
                query=query,
                locality=locality,
                lead_status=lead_status,
                lead_source=lead_source,
                sort_by=sort_by,
                ascending=ascending,
                limit=limit,
                offset=offset,
            )
            self._send_json(200, {"ok": True, "customers": customers, "count": len(customers)})
            return

        elif path == "/api/crm/export.csv":
            csv_data = crm.export_csv()
            body = csv_data.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="heritage_crm_customers.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
            return

        elif path == "/api/catalogue":
            category = query_params.get("category", [""])[0] or None
            items = db.get_catalogue(category)
            self._send_json(200, {"ok": True, "items": items, "count": len(items)})
            return

        elif path == "/api/appointments":
            status = query_params.get("status", [""])[0] or None
            limit = int(query_params.get("limit", [100])[0])
            apts = appointment_engine.list_appointments(status=status, limit=limit)
            self._send_json(200, {"ok": True, "appointments": apts, "count": len(apts)})
            return

        elif path == "/api/growth/metrics":
            metrics = growth_engine.get_business_growth_metrics()
            self._send_json(200, {"ok": True, "metrics": metrics})
            return

        elif path == "/api/growth/follow_ups":
            pending = growth_engine.evaluate_pending_follow_ups()
            self._send_json(200, {"ok": True, "pending": pending, "count": len(pending)})
            return

        elif path == "/api/quotations":
            phone = query_params.get("phone", [""])[0] or None
            status = query_params.get("status", [""])[0] or None
            if phone:
                quotes = pricing_engine.get_quotations_for_customer(phone)
            else:
                quotes = pricing_engine.get_all_quotations(status)
            self._send_json(200, {"ok": True, "quotations": quotes, "count": len(quotes)})
            return

        if path == "/api/conversations":
            sessions = carpenter_agent.sessions.get_all()
            self._send_json(200, {"ok": True, "conversations": sessions})
            return

        elif path.startswith("/api/conversations/"):
            raw_phone = urllib.parse.unquote(path.split("/api/conversations/")[1].strip())
            phone = raw_phone.lstrip("+").strip()
            clean_p = sanitize_phone(phone)

            # 1. Check in-memory session store
            session = (
                carpenter_agent.sessions.get(phone)
                or carpenter_agent.sessions.get(raw_phone)
                or (carpenter_agent.sessions.get(clean_p) if clean_p else None)
            )

            # 2. Check SQLite persistent database
            db_history = crm.get_conversation_history(phone)
            if not db_history and clean_p:
                db_history = crm.get_conversation_history(clean_p)
            if not db_history and raw_phone != phone:
                db_history = crm.get_conversation_history(raw_phone)

            if session:
                sess_dict = session.to_dict()
                if db_history and len(db_history) > len(sess_dict.get("history", [])):
                    sess_dict["history"] = db_history
                self._send_json(200, {"ok": True, "conversation": sess_dict})
            elif db_history:
                cust = (
                    crm.get_customer(phone)
                    or (crm.get_customer(clean_p) if clean_p else None)
                    or (crm.get_customer(raw_phone) if raw_phone != phone else None)
                    or {}
                )
                conv_data = {
                    "phone_number": phone,
                    "customer_name": cust.get("name", "Client"),
                    "language": cust.get("language", "en"),
                    "project_type": cust.get("project_type"),
                    "dimensions": cust.get("dimensions"),
                    "lead_status": cust.get("lead_status", "NEW_ENQUIRY"),
                    "human_handover": bool(cust.get("human_handover", 0)),
                    "locality": cust.get("locality"),
                    "history": db_history,
                }
                self._send_json(200, {"ok": True, "conversation": conv_data})
            else:
                cust = (
                    crm.get_customer(phone)
                    or (crm.get_customer(clean_p) if clean_p else None)
                    or (crm.get_customer(raw_phone) if raw_phone != phone else None)
                )
                if cust:
                    conv_data = {
                        "phone_number": phone,
                        "customer_name": cust.get("name", "Client"),
                        "language": cust.get("language", "en"),
                        "project_type": cust.get("project_type"),
                        "dimensions": cust.get("dimensions"),
                        "lead_status": cust.get("lead_status", "NEW_ENQUIRY"),
                        "human_handover": bool(cust.get("human_handover", 0)),
                        "locality": cust.get("locality"),
                        "history": [],
                    }
                    self._send_json(200, {"ok": True, "conversation": conv_data})
                else:
                    self._send_json(404, {"ok": False, "error": "Conversation not found"})
            return

        elif path == "/api/logs":
            self._send_json(200, {
                "ok": True,
                "logs": audit_logs.get_recent(),
                "outbound": whatsapp_channel.get_recent_history(),
            })
            return

        elif path == "/api/materials":
            self._send_json(200, {"ok": True, "materials": MATERIALS_KB})
            return

        elif path == "/api/growth/marketing/calendar":
            calendar = growth_engine.get_weekly_content_calendar()
            self._send_json(200, {"ok": True, "calendar": calendar})
            return

        elif path == "/api/appointments/schedule":
            sched = appointment_engine.get_workshop_schedule()
            self._send_json(200, {"ok": True, "schedule": sched})
            return

        elif path == "/api/operating_mode":
            self._send_json(200, {
                "ok": True,
                "ai_provider": "gemini" if config.is_gemini_configured else "offline_master_carpenter_engine",
                "is_gemini_configured": config.is_gemini_configured,
                "model": config.GEMINI_MODEL,
                "channel": config.CHANNEL,
                "workshop_name": config.WORKSHOP_NAME,
                "carpenter_name": config.CARPENTER_NAME,
                "tax_settings": {
                    "gst_enabled": config.GST_ENABLED,
                    "gst_rate": config.GST_RATE,
                    "regime": config.TAX_REGIME,
                },
                "timezone": config.WORKSHOP_TIMEZONE,
                "city": config.WORKSHOP_CITY,
            })
            return

        elif path == "/health":
            self._send_json(200, {
                "status": "healthy",
                "service": "AI Carpenter Assistant",
                "channel": config.CHANNEL,
                "whatsapp_configured": config.is_whatsapp_configured,
                "gemini_configured": config.is_gemini_configured,
                "app_secret_configured": config.is_app_secret_configured,
                "model": config.GEMINI_MODEL,
                "timestamp": time.time(),
            })
            return

        # Fallback 404
        self._send_text(404, "404 Not Found")

    def do_POST(self) -> None:
        """Handle incoming POST requests."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        client_ip = self.client_address[0] if self.client_address else "127.0.0.1"

        # Read request body
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_length) if content_length > 0 else b"{}"
        except Exception as e:
            logger.error(f"Failed to read POST body: {e}")
            self._send_json(400, {"ok": False, "error": "Invalid body"})
            return

        # 0. Admin Login & Session Generation
        if path == "/api/admin/login":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return
            pwd = str(payload.get("password") or "").strip()
            if verify_password(pwd, getattr(config, "ADMIN_PASSWORD_HASH", "")) or verify_password(pwd, config.ADMIN_PASSWORD):
                token = create_admin_session("Rajesh Sharma")
                self._send_json(200, {
                    "ok": True,
                    "token": token,
                    "workshop": config.WORKSHOP_NAME,
                    "carpenter": config.CARPENTER_NAME,
                    "expires_in": 86400,
                })
            else:
                self._send_json(401, {"ok": False, "error": "Invalid admin password"})
            return

        # 1. Meta WhatsApp Webhook Inbound Message Endpoint
        if path == "/webhook/whatsapp":
            if not public_api_limiter.is_allowed(client_ip):
                self._send_json(429, {"ok": False, "error": "Too many webhook requests."})
                return

            # HMAC SHA-256 payload authenticity validation
            sig_header = self.headers.get("X-Hub-Signature-256")
            if config.is_app_secret_configured:
                if not verify_hmac_signature(raw_body, sig_header, config.WHATSAPP_APP_SECRET):
                    logger.warning("[HMAC FAILURE] Signature mismatch on incoming WhatsApp payload")
                    audit_logs.log("HMAC_FAILED", "Incoming payload failed HMAC SHA-256 verification")
                    self._send_json(403, {"ok": False, "error": "Invalid signature"})
                    return
                else:
                    audit_logs.log("HMAC_SUCCESS", "Payload signature verified via HMAC SHA-256")
            else:
                if sig_header:
                    audit_logs.log("HMAC_INFO", "X-Hub-Signature-256 received (WHATSAPP_APP_SECRET not set in config)")

            # Parse JSON payload
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            # Extract message details from standard Meta payload or simplified simulator payload
            messages_to_process: list[Tuple[str, str, Optional[str], Optional[Dict[str, Any]], str]] = []

            if "entry" in payload:
                # Standard Meta WhatsApp Cloud API Webhook payload
                for entry in payload.get("entry", []):
                    for change in entry.get("changes", []):
                        val = change.get("value", {})
                        if val.get("messaging_product") != "whatsapp":
                            continue

                        # Extract contact names if available
                        contacts_map = {}
                        for c in val.get("contacts", []):
                            contacts_map[c.get("wa_id", "")] = c.get("profile", {}).get("name", "Customer")

                        # Process received messages
                        for msg in val.get("messages", []):
                            msg_id = msg.get("id", "")
                            sender = msg.get("from", "")
                            msg_type = msg.get("type", "text")
                            customer_name = contacts_map.get(sender, "Customer")

                            text_body = ""
                            media_info = None

                            if msg_type == "text":
                                text_body = msg.get("text", {}).get("body", "")
                            elif msg_type == "image":
                                img = msg.get("image", {})
                                text_body = img.get("caption", "[Customer sent a photo]")
                                media_info = {
                                    "type": "image",
                                    "id": img.get("id"),
                                    "mime_type": img.get("mime_type", "image/jpeg"),
                                }
                            elif msg_type == "document":
                                doc = msg.get("document", {})
                                text_body = doc.get("caption", f"[Customer sent a document: {doc.get('filename', 'doc')}]")
                                media_info = {
                                    "type": "document",
                                    "id": doc.get("id"),
                                    "filename": doc.get("filename"),
                                }
                            elif msg_type == "interactive":
                                inter = msg.get("interactive", {})
                                text_body = (
                                    inter.get("button_reply", {}).get("title")
                                    or inter.get("list_reply", {}).get("title")
                                    or "[Interactive selection]"
                                )
                            else:
                                text_body = f"[{msg_type} message received]"

                            if sender and text_body:
                                messages_to_process.append((sender, text_body, customer_name, media_info, msg_id))

            elif "messages" in payload or "from" in payload:
                # Direct/simplified test format
                phone = str(payload.get("from", "9876543210"))
                text = payload.get("text", "")
                name = payload.get("name", "Customer")
                msg_id = payload.get("id", f"msg_{int(time.time() * 1000)}")
                messages_to_process.append((phone, text, name, None, msg_id))

            # Immediate 200 OK acknowledgment to Meta
            self._send_json(200, {"status": "received", "count": len(messages_to_process)})

            # Process valid messages asynchronously in background
            for sender, text, name, media, msg_id in messages_to_process:
                if deduplicator.is_duplicate(msg_id):
                    logger.info(f"[DEDUPLICATED] Ignored repeated message {msg_id}")
                    continue

                # Launch async processing worker thread
                worker = threading.Thread(
                    target=async_process_and_reply,
                    args=(sender, text, name, media, msg_id),
                    daemon=True,
                )
                worker.start()

            return

        # 2. Simulator Direct API (Synchronous simulation for the web UI)
        if path == "/api/simulate":
            if not simulation_limiter.is_allowed(client_ip):
                self._send_json(429, {"ok": False, "error": "Rate limit exceeded. Please wait a moment."})
                return
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("from") or payload.get("phone") or "9876543210")
            text = payload.get("text") or payload.get("message") or ""
            name = payload.get("name", "Customer")
            msg_id = payload.get("id", f"sim_{int(time.time() * 1000)}")

            if deduplicator.is_duplicate(msg_id):
                self._send_json(200, {"ok": True, "duplicate": True, "message": "Duplicate ignored"})
                return

            # Direct generation with full response return
            agent_result = carpenter_agent.process_message(
                sender_phone=phone,
                message_text=text,
                customer_name=name,
            )

            # Record in whatsapp channel simulation
            whatsapp_channel.send_message(phone, agent_result["response_text"])

            self._send_json(200, {
                "ok": True,
                "reply": agent_result["response_text"],
                "source": agent_result["source"],
                "latency_ms": agent_result["latency_ms"],
                "session": agent_result["session"],
            })
            return

        # Marketing Assistant: Generate Content API
        if path == "/api/growth/marketing/generate":
            if not self._is_admin_authenticated():
                self._send_json(401, {"ok": False, "error": "Admin authentication required"})
                return
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return
            cat = payload.get("category", "wardrobe")
            obj = payload.get("objective", "education")
            fmt = payload.get("format_type", "instagram_post")
            lang = payload.get("language", "en")
            content = growth_engine.generate_marketing_content(cat, obj, fmt, lang)
            self._send_json(200, {"ok": True, "marketing_content": content})
            return

        # Quotations: Calculate Turnkey Estimate API
        if path == "/api/quotations/calculate":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return
            p_type = payload.get("project_type", "Custom Wardrobe")
            dims = payload.get("dimensions", "10x8")
            finish = payload.get("finish", "laminate")
            dim_info = pricing_engine.parse_dimension_details(dims)
            breakdown = pricing_engine.calculate_turnkey_breakdown(p_type, dim_info, finish)
            self._send_json(200, {"ok": True, "breakdown": breakdown})
            return

        # Phase 2: Appointments API
        if path == "/api/appointments/book":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("phone", "")).strip()
            slot = str(payload.get("slot_time") or "Saturday at 11:30 AM").strip()
            address = str(payload.get("address", "")).strip() or None
            scope = str(payload.get("project_scope", "")).strip() or None
            if not phone:
                self._send_json(400, {"ok": False, "error": "phone is required"})
                return

            crm.get_or_create_customer(phone)
            apt = appointment_engine.create_or_request_visit(
                phone=phone,
                slot_time=slot,
                address=address,
                project_scope=scope,
            )
            audit_logs.log("APPOINTMENT_BOOKED", f"Booked site visit for {phone} at {slot}")
            self._send_json(200, {"ok": True, "appointment": apt})
            return

        elif path == "/api/appointments/reschedule":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("phone", "")).strip()
            new_slot = str(payload.get("new_slot", "")).strip()
            if not phone or not new_slot:
                self._send_json(400, {"ok": False, "error": "phone and new_slot are required"})
                return

            ok = appointment_engine.reschedule_visit(phone, new_slot)
            audit_logs.log("APPOINTMENT_RESCHEDULED", f"Rescheduled {phone} to {new_slot}")
            self._send_json(200, {"ok": ok, "message": "Rescheduled" if ok else "Appointment not found"})
            return

        elif path == "/api/appointments/cancel":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("phone", "")).strip()
            reason = str(payload.get("reason", "")).strip()
            if not phone:
                self._send_json(400, {"ok": False, "error": "phone is required"})
                return

            ok = appointment_engine.cancel_visit(phone, reason=reason)
            audit_logs.log("APPOINTMENT_CANCELLED", f"Cancelled appointment for {phone}: {reason}")
            self._send_json(200, {"ok": ok, "message": "Cancelled" if ok else "Appointment not found"})
            return

        elif path == "/api/growth/send_follow_up":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("phone", "")).strip()
            if not phone:
                self._send_json(400, {"ok": False, "error": "phone is required"})
                return

            msg_info = growth_engine.generate_follow_up_message(phone)
            reply_text = msg_info["text"]
            dispatch_res = whatsapp_channel.send_message(phone, reply_text)
            audit_logs.log("FOLLOW_UP_SENT", f"Sent growth follow-up nurture message to {phone}")
            self._send_json(200, {"ok": True, "dispatched": True, "text": reply_text, "dispatch": dispatch_res})
            return

        # 3. Admin Quotation Approval Endpoint
        if path == "/api/quotations/approve":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            if not self._is_admin_authenticated(payload):
                self._send_json(401, {"ok": False, "error": "Admin authentication required to approve quotations"})
                return

            qid = str(payload.get("quotation_id", "")).strip()
            approved_by = str(payload.get("approved_by") or config.CARPENTER_NAME).strip()
            if not qid:
                self._send_json(400, {"ok": False, "error": "quotation_id is required"})
                return

            success = pricing_engine.approve_quotation(qid, approved_by=approved_by)
            if success:
                audit_logs.log("QUOTATION_APPROVED", f"Quotation {qid} approved by {approved_by}")
                self._send_json(200, {"ok": True, "quotation_id": qid, "status": "approved", "approved_by": approved_by})
            else:
                self._send_json(404, {"ok": False, "error": f"Quotation {qid} not found"})
            return

        # 4. Human Handover Toggle Endpoint
        if path == "/api/handover":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            phone = str(payload.get("phone", "")).strip()
            enabled = bool(payload.get("human_handover", True))
            if not phone:
                self._send_json(400, {"ok": False, "error": "phone is required"})
                return

            crm.toggle_human_handover(phone, enabled)
            session = carpenter_agent.sessions.get(phone)
            if session:
                session.human_handover = enabled
            mem = state_machine.get_or_create(phone)
            mem.human_handover = enabled

            audit_logs.log(
                "HANDOVER_TOGGLED",
                f"Human handover {'ACTIVATED' if enabled else 'DEACTIVATED'} for {phone}",
            )
            self._send_json(200, {"ok": True, "phone": phone, "human_handover": enabled})
            return

        # 5. Catalogue Rate / Item Management Endpoint
        if path == "/api/catalogue":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"JSON parse error: {e}"})
                return

            action = payload.get("action", "update_rate")
            item_id = str(payload.get("item_id", "")).strip()
            if not item_id:
                self._send_json(400, {"ok": False, "error": "item_id is required"})
                return

            if action == "add":
                name = str(payload.get("name", item_id))
                category = str(payload.get("category", "board"))
                unit = str(payload.get("unit", "sq.ft"))
                rate = float(payload.get("rate", 0.0))
                source = str(payload.get("source", "Admin Update"))
                desc = str(payload.get("description", ""))
                db.add_catalogue_item(item_id, name, category, unit, rate, source=source, description=desc)
                audit_logs.log("CATALOGUE_ADD", f"Added item {item_id} at ₹{rate}/{unit}")
                self._send_json(200, {"ok": True, "message": "Item added", "item_id": item_id})
                return
            else:
                rate = float(payload.get("rate", 0.0))
                source = str(payload.get("source", "Workshop Rate Update"))
                updated = db.update_catalogue_rate(item_id, rate, source=source)
                audit_logs.log("CATALOGUE_UPDATE", f"Updated {item_id} rate to ₹{rate}")
                self._send_json(200, {"ok": True, "item_id": item_id, "updated": updated, "rate": rate})
                return

        # 3. Manual Master Reply from Carpenter Dashboard
        if path == "/api/manual_reply":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
                return

            phone = str(payload.get("phone", ""))
            text = str(payload.get("text", "")).strip()
            if not phone or not text:
                self._send_json(400, {"ok": False, "error": "phone and text are required"})
                return

            session = carpenter_agent.sessions.get_or_create(phone)
            session.history.append({
                "role": "model",
                "text": text,
                "timestamp": time.time(),
                "source": "manual_carpenter_override",
            })
            session.updated_at = time.time()
            session.human_handover = True

            # Persist to database
            crm.append_message(
                phone=phone,
                role="model",
                text=text,
                stage=session.lead_status or "HUMAN_HANDOVER",
                source="manual_carpenter_override",
            )
            crm.set_human_handover(phone, True)

            dispatch_res = whatsapp_channel.send_message(phone, text)
            audit_logs.log("MANUAL_REPLY", f"Master Carpenter sent manual message to {phone}")
            self._send_json(200, {"ok": True, "dispatch": dispatch_res})
            return

        # 4. Clear Sessions & Logs for fresh testing
        if path == "/api/reset":
            carpenter_agent.sessions.clear()
            whatsapp_channel.outbound_history.clear()
            audit_logs.log("SYSTEM_RESET", "Conversation sessions and audit logs cleared.")
            self._send_json(200, {"ok": True, "message": "All sessions reset"})
            return

        # Fallback 404
        self._send_json(404, {"ok": False, "error": "Not Found"})


def safe_print(text: str) -> None:
    """Safe print helper that gracefully handles any Windows terminal codec."""
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", errors="replace").decode("ascii"))


def run_server(host: Optional[str] = None, port: Optional[int] = None) -> None:
    """Run the AI Carpenter HTTP server."""
    bind_host = host or config.HOST
    bind_port = port or config.PORT
    display_host = "localhost" if bind_host in ("0.0.0.0", "") else bind_host

    server = http.server.ThreadingHTTPServer((bind_host, bind_port), CarpenterRequestHandler)
    safe_print("=" * 70)
    safe_print("  [+] HERITAGE WOODWORKS - AI MASTER CARPENTER SERVICE")
    safe_print("=" * 70)
    safe_print(f"  * Local Web Simulator   : http://{display_host}:{bind_port}/simulator")
    safe_print(f"  * Workshop Dashboard UI : http://{display_host}:{bind_port}/carpenter")
    safe_print(f"  * WhatsApp Web Access   : http://{display_host}:{bind_port}/whatsapp")
    safe_print(f"  * WhatsApp Webhook URL  : http://{display_host}:{bind_port}/webhook/whatsapp")
    safe_print(f"  * Server Listening on   : {bind_host}:{bind_port}")
    safe_print(f"  * Channel Mode          : {config.CHANNEL.upper()}")
    safe_print(f"  * Gemini Configured     : {config.is_gemini_configured} ({config.GEMINI_MODEL})")
    safe_print(f"  * WhatsApp API Live     : {config.is_whatsapp_configured}")
    safe_print(f"  * Webhook Verify Token  : {config.WHATSAPP_VERIFY_TOKEN}")
    safe_print(f"  * App Secret HMAC Valid : {config.is_app_secret_configured}")
    safe_print("=" * 70)
    safe_print("Tip: Open http://localhost:8000/simulator or http://localhost:8000/carpenter in Chrome!")
    safe_print("Press Ctrl+C to stop the server.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down AI Carpenter Assistant...")
        server.server_close()
        sys.exit(0)


if __name__ == "__main__":
    run_server()
