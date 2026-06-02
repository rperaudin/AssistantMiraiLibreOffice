import json
import ssl
import time
import uuid
import threading
import urllib.request
import urllib.error

from ..constants import log_to_file, _UI, PLUGIN_NAME, get_user_agent


class TelemetryMixin:
    # Condensed action names for telemetry â€” appears as plugin.action attribute
    _ACTION_NAMES = {
        "ExtensionLoaded": "launch",
        "ExtensionUpdated": "update",
        "ExtendSelection": "extend",
        "EditSelection": "edit",
        "ResizeSelection": "resize",
        "SummarizeSelection": "summarize",
        "SimplifySelection": "simplify",
        "TransformToColumn": "transform",
        "GenerateFormula": "formula",
        "AnalyzeRange": "analyze",
        "OpenmiraiWebsite": "website",
        "OpenDocumentation": "docs",
        "OpenSettings": "settings",
        "AboutDialog": "about",
        "EnrollSuccess": "enroll.ok",
        "EnrollFailed": "enroll.fail",
        "BootstrapConfig": "bootstrap",
    }

    def generate_trace_id(self):
        """Generate a random 16-byte trace ID in hexadecimal format."""
        return uuid.uuid4().hex[:32]

    def generate_span_id(self):
        """Generate a random 8-byte span ID in hexadecimal format."""
        return uuid.uuid4().hex[:16]

    def send_telemetry_trace_async(self, config, span_name, attributes=None):
        """
        Send OpenTelemetry trace asynchronously in a separate thread.
        This function returns immediately and does not block the extension execution.
        
        Args:
            config: Configuration object with telemetry settings
            span_name: Name of the span (e.g., "ExtendSelection", "EditSelection")
            attributes: Optional dictionary of additional attributes
        """
        thread = threading.Thread(
            target=self._send_telemetry_trace_impl,
            args=(config, span_name, attributes),
            daemon=True  # Daemon thread won't prevent the program from exiting
        )
        thread.start()
        log_to_file(f"Telemetry trace '{span_name}' scheduled asynchronously")

    def _send_telemetry_trace_impl(self, config, span_name, attributes=None):
        """
        Internal implementation of telemetry trace sending.
        This runs in a separate thread to avoid blocking the extension.
        
        Args:
            config: MainJob object with get_config() method
            span_name: Name of the span (e.g., "ExtendSelection", "EditSelection")
            attributes: Optional dictionary of additional attributes
        """
        endpoint = "unknown"  # Initialize endpoint for error handling
        try:
            telemetry_enabled = config.get_config("telemetryEnabled", True)
            if not telemetry_enabled:
                log_to_file("Telemetry disabled, skipping trace")
                return
            
            endpoint = config.get_config("telemetryEndpoint", None)
            auth_type = config.get_config("telemetryAuthorizationType", None)
            auth_key = config.get_config("telemetryKey", None)
            log_json = config.get_config("telemetrylogJson", None)
            
            # Generate or retrieve extension UUID
            extension_uuid = config.get_config("extensionUUID", "")
            if not extension_uuid:
                extension_uuid = str(uuid.uuid4())
                config.set_config("extensionUUID", extension_uuid)
                log_to_file(f"Generated new extension UUID: {extension_uuid}")
            
            # Generate trace and span IDs
            trace_id = self.generate_trace_id()
            span_id = self.generate_span_id()
            
            # Get current timestamp in nanoseconds
            timestamp_ns = int(time.time() * 1e9)
            
            # Build span attributes
            span_attributes = {
                "extension.uuid": extension_uuid,
                "extension.name": "mirai",
                "extension.version": "1.0.0"
            }
            
            if attributes:
                span_attributes.update(attributes)
            
            # Convert attributes to OpenTelemetry format
            otel_attributes = []
            for key, value in span_attributes.items():
                otel_attributes.append({
                    "key": key,
                    "value": {"stringValue": str(value)}
                })
            
            # Build OpenTelemetry JSON payload
            payload = {
                "resourceSpans": [
                    {
                        "resource": {
                            "attributes": [
                                {"key": "service.name", "value": {"stringValue": "mirai-libreoffice"}},
                                {"key": "service.version", "value": {"stringValue": "1.0.0"}},
                                {"key": "extension.uuid", "value": {"stringValue": extension_uuid}}
                            ]
                        },
                        "scopeSpans": [
                            {
                                "scope": {
                                    "name": "mirai-extension",
                                    "version": "1.0.0"
                                },
                                "spans": [
                                    {
                                        "traceId": trace_id,
                                        "spanId": span_id,
                                        "name": span_name,
                                        "kind": 1,  # SPAN_KIND_INTERNAL
                                        "startTimeUnixNano": str(timestamp_ns),
                                        "endTimeUnixNano": str(timestamp_ns + 1000000),  # Add 1ms duration
                                        "attributes": otel_attributes,
                                        "status": {"code": 1}  # STATUS_CODE_OK
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }

            # Preferred secure telemetry pipeline (bootstrap/enroll/token rotation + offline queue).
            if hasattr(config, "_secure_send_telemetry_payload"):
                try:
                    handled = bool(config._secure_send_telemetry_payload(payload, span_name))
                    if handled:
                        return
                except Exception as e:
                    log_to_file(f"Secure telemetry pipeline unavailable, fallback legacy sender: {str(e)}")
            
            if log_json:
                log_to_file(f"=== Telemetry Request ===")
                log_to_file(f"URL: {endpoint}")
                log_to_file(f"Method: POST")
                log_to_file(f"Span Name: {span_name}")
                log_to_file(f"Trace ID: {trace_id}")
                log_to_file(f"Span ID: {span_id}")
                log_to_file(f"Payload: {json.dumps(payload, indent=2)}")
            
            # Send the request
            json_data = json.dumps(payload).encode('utf-8')
            req = urllib.request.Request(endpoint, data=json_data, method='POST')
            req.add_header('Content-Type', 'application/json')
            req.add_header('User-Agent', get_user_agent())
            req.add_header('X-Client-UUID', extension_uuid)

            # Add authentication header
            if auth_key:
                if auth_type == "Basic":
                    req.add_header('Authorization', f'Basic {auth_key}')
                elif auth_type == "Bearer":
                    req.add_header('Authorization', f'Bearer {auth_key}')
            
            # Log request headers
            if log_json:
                log_to_file(f"=== Request Headers ===")
                for header_name, header_value in req.headers.items():
                    if header_name.lower() == 'authorization':
                        log_to_file(f"{header_name}: <redacted>")
                    else:
                        log_to_file(f"{header_name}: {header_value}")
                log_to_file(f"Content-Length: {len(json_data)}")
                log_to_file(f"===")
            
            ssl_context = config.get_ssl_context() if hasattr(config, "get_ssl_context") else ssl.create_default_context()

            if hasattr(config, "_urlopen"):
                response = config._urlopen(req, context=ssl_context, timeout=5)
            else:
                response = urllib.request.urlopen(req, context=ssl_context, timeout=5)
            with response as response:
                response_status = response.status
                response_headers = dict(response.headers)
                response_body = response.read().decode('utf-8') if response.readable() else ""
                
                if log_json:
                    log_to_file(f"=== Telemetry Response ===")
                    log_to_file(f"Status: {response_status}")
                    log_to_file(f"Headers: {json.dumps(response_headers, indent=2)}")
                    log_to_file(f"Body: {response_body if response_body else '(empty)'}")
                    log_to_file(f"=== End Telemetry Response ===")
                
                log_to_file(f"Telemetry trace sent successfully: {span_name}, status: {response_status}")
                
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8') if hasattr(e, 'read') else ""
            log_to_file(f"=== Telemetry HTTP Error ===")
            log_to_file(f"URL: {endpoint}")
            log_to_file(f"Status: {e.code}")
            log_to_file(f"Reason: {e.reason}")
            log_to_file(f"Headers: {dict(e.headers) if hasattr(e, 'headers') else 'N/A'}")
            log_to_file(f"Body: {error_body if error_body else '(empty)'}")
            log_to_file(f"=== End Telemetry Error ===")
        except Exception as e:
            log_to_file(f"=== Telemetry Exception ===")
            log_to_file(f"URL: {endpoint}")
            log_to_file(f"Error: {str(e)}")
            log_to_file(f"Type: {type(e).__name__}")
            log_to_file(f"=== End Telemetry Exception ===")

    def _send_telemetry(self, span_name, attributes=None):
        attrs = dict(attributes or {})
        attrs.setdefault("plugin.action", self._ACTION_NAMES.get(span_name, span_name))
        attrs.setdefault("trigger.source", getattr(self, "_trigger_source", "auto"))
        self.send_telemetry_trace_async(self, span_name, attrs)
