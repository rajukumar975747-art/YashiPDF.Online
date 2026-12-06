from email.parser import BytesParser
from email.policy import default as email_default_policy
from http.server import BaseHTTPRequestHandler
from io import BytesIO

from pypdf import PdfReader, PdfWriter


MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB limit


def _parse_multipart(content_type: str, body: bytes):
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header + body)
    fields = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            payload = part.get_payload(decode=True) or b""
            filename = part.get_filename()
            if filename is not None:
                fields[name] = payload
            else:
                fields[name] = payload.decode("utf-8", errors="replace")
    return fields


class handler(BaseHTTPRequestHandler):
    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "https://www.yashipdf.online")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_POST(self):
        try:
            content_length_raw = self.headers.get("Content-Length")
            if not content_length_raw or not content_length_raw.isdigit():
                self._text_response(400, "Missing or invalid Content-Length header. Please upload a PDF file and password.")
                return

            content_length = int(content_length_raw)
            if content_length <= 0:
                self._text_response(400, "Empty request body. PDF file and password are required.")
                return
            if content_length > MAX_UPLOAD_BYTES:
                self._text_response(413, "Uploaded PDF exceeds the 25 MB limit.")
                return

            content_type = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in content_type.lower():
                self._text_response(400, "Content-Type must be multipart/form-data.")
                return

            body = self.rfile.read(content_length)
            fields = _parse_multipart(content_type, body)

            input_bytes = fields.get("file")
            password = str(fields.get("password", "")).strip()

            if not input_bytes or not isinstance(input_bytes, (bytes, bytearray)):
                self._text_response(400, "PDF file is required.")
                return
            if not password:
                self._text_response(400, "Password cannot be empty.")
                return

            reader = PdfReader(BytesIO(input_bytes))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    self._text_response(400, "Encrypted PDFs must be unlocked before re-locking.")
                    return

            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)

            if reader.metadata:
                writer.add_metadata({key: str(value) for key, value in reader.metadata.items() if value})

            writer.encrypt(user_password=password, owner_password=password, algorithm="AES-256")
            output = BytesIO()
            writer.write(output)
            pdf_out = output.getvalue()

            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(pdf_out)))
            self.send_header("Content-Disposition", 'attachment; filename="yashipdf_secured_locked.pdf"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(pdf_out)
        except Exception as exc:
            self._text_response(500, f"Unable to lock PDF: {exc}")

    def _text_response(self, status, message):
        data = message.encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
