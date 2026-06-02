import json
import os
import socket
import threading
import time
import urllib.request
import urllib.error
import uno

from ..constants import _with_user_agent, _redacted_headers, _curl_headers_for_log, log_to_file

_MIRAI_DIR = os.path.dirname(os.path.dirname(__file__))

class LlmMixin:
    def _auth_header(self):
        name = str(self.get_config("authHeaderName", "Authorization")).strip() or "Authorization"
        prefix = str(self.get_config("authHeaderPrefix", "Bearer ")).strip() or "Bearer"
        if prefix and not prefix.endswith(" "):
            prefix = prefix + " "
        return name, prefix
    def _split_endpoint_api_path(self, endpoint, is_openwebui):
        endpoint = (endpoint or "").rstrip("/")
        if endpoint.endswith("/api") or endpoint.endswith("/v1"):
            return endpoint, ""
        api_path = "/api" if is_openwebui else "/v1"
        return endpoint, api_path

    def _build_auth_headers(self, api_key):
        """Build standard JSON + auth headers for API calls."""
        headers = {"Content-Type": "application/json"}
        if api_key:
            header_name, header_prefix = self._auth_header()
            headers[header_name] = f"{header_prefix}{api_key}"
        return headers

    def _fetch_models(self, endpoint, api_key, is_openwebui, include_info=False):
        """
        Fetch models from the API endpoint.

        Returns a list of model IDs when include_info=False,
        or a (list, dict) tuple of (model_ids, descriptions) when include_info=True.
        """
        endpoint, api_path = self._split_endpoint_api_path(endpoint, is_openwebui)
        api_key = self._effective_api_token(api_key)
        url = endpoint + api_path + "/models" if api_path else endpoint + "/models"
        headers = self._build_auth_headers(api_key)

        try:
            log_to_file(f"Models fetch curl: curl -i {_curl_headers_for_log(headers)} '{url}'")
        except Exception:
            pass

        try:
            request = urllib.request.Request(url, headers=_with_user_agent(headers))
            with self._urlopen(request, context=self.get_ssl_context(), timeout=10) as response:
                payload = response.read().decode("utf-8")
            data = json.loads(payload)
        except Exception as e:
            log_to_file(f"Failed to fetch models: {str(e)}")
            return ([], {}) if include_info else []

        if include_info:
            log_to_file(f"Models API raw response: {payload[:2000]}")

        models = []
        descriptions = {}

        def _add_model(item):
            if not isinstance(item, dict):
                return
            model_id = item.get("id") or item.get("model") or item.get("name")
            if not model_id:
                return
            model_id = str(model_id)
            models.append(model_id)
            if include_info:
                info = item.get("info") or {}
                meta = info.get("meta") or {}
                description = (
                    meta.get("description")
                    or info.get("description")
                    or item.get("description")
                    or item.get("summary")
                    or item.get("name")
                    or item.get("owned_by")
                )
                if description:
                    descriptions[model_id] = str(description)

        items = []
        if isinstance(data, dict):
            items = data.get("data") or data.get("models") or []
        elif isinstance(data, list):
            items = data

        for item in items:
            if isinstance(item, str) and not include_info:
                models.append(item)
            else:
                _add_model(item)

        return (models, descriptions) if include_info else models

    def _fetch_models_list(self, endpoint, api_key, is_openwebui):
        return self._fetch_models(endpoint, api_key, is_openwebui, include_info=False)

    def _fetch_models_info(self, endpoint, api_key, is_openwebui):
        return self._fetch_models(endpoint, api_key, is_openwebui, include_info=True)

    def _refresh_config_to_local(self, cancel_flag=None):
        if cancel_flag and cancel_flag.get("cancel"):
            log_to_file("Reload config: canceled before fetch")
            return {}
        config_data = self._fetch_config(force=True)
        if not config_data:
            log_to_file("Reload config: failed to fetch config_data")
            return {}
        if cancel_flag and cancel_flag.get("cancel"):
            log_to_file("Reload config: canceled after fetch")
            return {}
        config_obj = config_data.get("config") if isinstance(config_data, dict) else None
        if isinstance(config_obj, dict):
            settings = config_obj
            log_to_file("Reload config: using config object")
        else:
            settings = self._select_settings(config_data)

        if not isinstance(settings, dict):
            if isinstance(config_data, dict):
                settings = config_data
                log_to_file("Reload config: using top-level config (no settings wrapper)")
            else:
                log_to_file(f"Reload config: no settings dict found (type={type(config_data).__name__})")
                return {}
        if "model" in settings:
            settings.pop("model", None)
        if "owuiEndpoint" in settings:
            settings.pop("owuiEndpoint", None)
        if "tokenOWUI" in settings:
            settings.pop("tokenOWUI", None)
        self._sync_keycloak_from_settings(settings, config_data)
        # Normalize keycloak fields if provided at top-level settings
        try:
            if "keycloakRealm" not in settings:
                for k in ("realm", "keycloak_realm"):
                    if k in settings and str(settings.get(k) or "").strip():
                        settings["keycloakRealm"] = str(settings.get(k)).strip()
                        break
            if "keycloakIssuerUrl" not in settings:
                for k in ("issuerUrl", "issuerURL", "issuer_url", "baseUrl", "base_url", "keycloakIssuerUrl"):
                    if k in settings and str(settings.get(k) or "").strip():
                        settings["keycloakIssuerUrl"] = str(settings.get(k)).strip()
                        break
            if "keycloakClientId" not in settings:
                for k in ("client_id", "clientId", "clientID", "keycloakClientId"):
                    if k in settings and str(settings.get(k) or "").strip():
                        settings["keycloakClientId"] = str(settings.get(k)).strip()
                        break
        except Exception:
            pass
        config_path = str(self._get_config_from_file("config_path", "/config/config.json"))
        bootstrap_url = str(self._get_config_from_file("bootstrap_url", "")).strip()
        normalized_url = f"{bootstrap_url.rstrip('/')}/{config_path.lstrip('/')}"
        log_to_file(f"Reload config URL computed: {normalized_url}")
        log_to_file(f"Reload config: url={normalized_url} keys={list(settings.keys())}")
        synced = []
        skipped = []
        for meta_key in ("lastversion", "updateUrl", "configVersion", "environment"):
            if isinstance(config_data, dict) and meta_key in config_data:
                meta_val = config_data.get(meta_key)
                if meta_val is None or (isinstance(meta_val, str) and meta_val.strip() == ""):
                    continue
                try:
                    self.set_config(meta_key, meta_val)
                    synced.append(meta_key)
                except Exception:
                    pass
        for key, value in settings.items():
            if value is None or (isinstance(value, str) and value.strip() == ""):
                skipped.append(key)
                continue
            if key in ("proxy_url", "proxy_username", "proxy_password"):
                try:
                    if isinstance(value, str) and len(value.strip()) < 5:
                        skipped.append(key)
                        continue
                except Exception:
                    pass
            try:
                self.set_config(key, value)
                synced.append(key)
            except Exception:
                pass
        log_to_file(f"Device management config synced locally: {synced}")
        if skipped:
            log_to_file(f"Device management config skipped empty values: {skipped}")
        return settings
    def _get_cached_models(self, endpoint, api_key, is_openwebui):
        key = (endpoint, api_key, bool(is_openwebui))
        now = time.time()
        if self._models_cache and self._models_cache_key == key:
            if (now - self._models_cache_loaded_at) < self._models_cache_ttl:
                return self._models_cache
        models = self._fetch_models_list(endpoint, api_key, is_openwebui)
        self._models_cache = models
        self._models_cache_key = key
        self._models_cache_loaded_at = now
        return models

    def _api_reachable(self, endpoint, headers, is_openwebui, path):
        endpoint = (endpoint or "").rstrip("/")
        if path.startswith("http://") or path.startswith("https://"):
            url = path
        else:
            if path.startswith("/"):
                url = endpoint + path
            else:
                url = endpoint + "/" + path
        try:
            request = urllib.request.Request(url, headers=_with_user_agent(headers))
            with self._urlopen(request, context=self.get_ssl_context(), timeout=5) as response:
                if response.status < 200 or response.status >= 300:
                    return False
                payload = response.read().decode("utf-8")
            json.loads(payload)
            return True
        except Exception:
            return False

    def _api_probe(self, endpoint, headers, path):
        endpoint = (endpoint or "").rstrip("/")
        if path.startswith("http://") or path.startswith("https://"):
            url = path
        else:
            if path.startswith("/"):
                url = endpoint + path
            else:
                url = endpoint + "/" + path
        try:
            request = urllib.request.Request(url, headers=_with_user_agent(headers))
            with self._urlopen(request, context=self.get_ssl_context(), timeout=5) as response:
                response.read()
                status = getattr(response, "status", None)
            return True, {"url": url, "status": status, "error": ""}
        except urllib.error.HTTPError as e:
            return True, {"url": url, "status": e.code, "error": f"http_{e.code}"}
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            return False, {"url": url, "status": None, "error": str(reason)}
        except socket.timeout:
            return False, {"url": url, "status": None, "error": "timeout"}
        except Exception as e:
            return False, {"url": url, "status": None, "error": str(e)}

    def _endpoint_connectivity_status(self, endpoint, is_openwebui):
        headers = {"Content-Type": "application/json"}
        endpoint_base, api_path = self._split_endpoint_api_path(endpoint, is_openwebui)
        checks = []
        if is_openwebui:
            checks.append("/health")
        models_path = (api_path + "/models") if api_path else "/models"
        checks.append(models_path)
        checks.append("/")
        last_detail = {"url": endpoint_base, "status": None, "error": "unknown"}
        for path in checks:
            ok, detail = self._api_probe(endpoint_base, headers, path)
            if ok:
                return True, detail
            last_detail = detail
        return False, last_detail

    def _api_status(self, endpoint, api_key, is_openwebui):
        anon_ok, _ = self._endpoint_connectivity_status(endpoint, is_openwebui)

        api_key = self._effective_api_token(api_key)
        auth_headers = {"Content-Type": "application/json"}
        if is_openwebui:
            header_name, header_prefix = self._auth_header()
            if api_key:
                auth_headers[header_name] = f"{header_prefix}{api_key}"
        elif api_key:
            header_name, header_prefix = self._auth_header()
            auth_headers[header_name] = f"{header_prefix}{api_key}"

        auth_ok = False
        if api_key:
            endpoint_base, api_path = self._split_endpoint_api_path(endpoint, is_openwebui)
            models_path = (api_path + "/models") if api_path else "/models"
            _, detail = self._api_probe(endpoint_base, auth_headers, models_path)
            status = detail.get("status")
            if status in (401, 403):
                auth_ok = False
                log_to_file(f"API auth probe rejected: status={status} url={detail.get('url')}")
            elif status is not None:
                # Accept non-auth errors (e.g. 404) as "auth reachable":
                # some providers do not expose /models despite valid credentials.
                auth_ok = True
            else:
                auth_ok = False

        return anon_ok, auth_ok

    def _choose_model_via_ai(self, description, endpoint, api_key, is_openwebui):
        api_key = self._effective_api_token(api_key)
        models = self._fetch_models_list(endpoint, api_key, is_openwebui)
        if not models:
            return None

        current_model = str(self.get_config("llm_default_models", "")).strip()
        model_for_request = current_model or models[0]
        endpoint, api_path = self._split_endpoint_api_path(endpoint, is_openwebui)
        if api_path:
            url = endpoint + api_path + "/chat/completions"
        else:
            url = endpoint + "/chat/completions"

        headers = {"Content-Type": "application/json"}
        if is_openwebui:
            header_name, header_prefix = self._auth_header()
            if api_key:
                headers[header_name] = f"{header_prefix}{api_key}"
        elif api_key:
            header_name, header_prefix = self._auth_header()
            headers[header_name] = f"{header_prefix}{api_key}"

        system_prompt = (
            "Select the best model id from the provided list. "
            "Return exactly one model id from the list and nothing else."
        )
        user_prompt = f"Use case: {description}\n\nModel list:\n" + "\n".join(models)
        data = {
            "model": model_for_request,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "max_tokens": 32,
            "temperature": 0,
            "stream": False
        }

        try:
            json_data = json.dumps(data).encode("utf-8")
            request = urllib.request.Request(url, data=json_data, headers=_with_user_agent(headers))
            request.get_method = lambda: 'POST'
            with self._urlopen(request, context=self.get_ssl_context(), timeout=20) as response:
                payload = response.read().decode("utf-8")
            response_data = json.loads(payload)
            choice = None
            if isinstance(response_data, dict) and response_data.get("choices"):
                first = response_data["choices"][0]
                if isinstance(first, dict):
                    message = first.get("message", {})
                    if isinstance(message, dict):
                        choice = message.get("content")
                    if not choice:
                        choice = first.get("text")
            if choice:
                candidate = choice.strip()
                if candidate in models:
                    return candidate
                for model_id in models:
                    if candidate.lower() in model_id.lower():
                        return model_id
        except Exception as e:
            log_to_file(f"Model AI search failed: {str(e)}")

        return models[0] if models else None


    def make_api_request(self, prompt, system_prompt="", max_tokens=15000, api_type=None):
        """
        Build a streaming chat/completions request for OpenAI-compatible endpoints.
        The api_type parameter is accepted for backwards compatibility but ignored
        â€” all requests use the chat/completions format.
        """
        try:
            max_tokens = int(max_tokens)
        except (TypeError, ValueError):
            max_tokens = 15000

        endpoint = str(self.get_config("llm_base_urls", "http://127.0.0.1:5000")).rstrip("/")
        api_key = self._effective_api_token(self.get_config("llm_api_tokens", ""))
        api_type = "chat"
        model = str(self.get_config("llm_default_models", ""))
        
        # Add default system prompt to ensure plain text output and language preservation.
        # /no_thinking prefix minimises reasoning tokens on Qwen3-style models.
        default_system_prompt = "/no_thinking\nRenvoie uniquement du texte brut. N'utilise pas de markdown, de blocs de code ni de symboles de formatage comme **, *, _, ou #. RÃˆGLE ABSOLUE : tu DOIS rÃ©pondre dans la MÃŠME LANGUE que le texte fourni par l'utilisateur. Si le texte est en franÃ§ais, rÃ©ponds en franÃ§ais. Si le texte est en anglais, rÃ©ponds en anglais. Ne change jamais la langue."
        if system_prompt:
            system_prompt = default_system_prompt + " " + system_prompt
        else:
            system_prompt = default_system_prompt
        
        log_to_file(f"=== API Request Debug ===")
        log_to_file(f"Endpoint: {endpoint}")
        log_to_file(f"API Type: {api_type}")
        log_to_file(f"Model: {model}")
        log_to_file(f"Max Tokens: {max_tokens}")

        headers = {
            'Content-Type': 'application/json'
        }

        endpoint, api_path = self._split_endpoint_api_path(endpoint, True)
        header_name, header_prefix = self._auth_header()
        if api_key:
            headers[header_name] = f'{header_prefix}{api_key}'

        url = endpoint + api_path + "/chat/completions"
        log_to_file(f"Full URL: {url}")
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        data = {
            'messages': messages,
            'max_tokens': max_tokens,
            'temperature': 1,
            'top_p': 0.9,
            'stream': True
        }

        if model:
            data["model"] = model
            try:
                model_lower = model.lower()
                model_limits = {
                    "deepseek-r1-distill-llama-70b": 8196,
                    "llama-3.3-70b-instruct": 4096,
                }
                limit = None
                for key, value in model_limits.items():
                    if key in model_lower:
                        limit = value
                        break
                if limit:
                    if max_tokens > limit:
                        max_tokens = limit
                        data["max_tokens"] = limit
                    data["max_completion_tokens"] = min(int(data.get("max_tokens", limit)), limit)
                    log_to_file(f"Max tokens clamped for {model}: {data['max_completion_tokens']}")
            except Exception:
                pass

        json_data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        log_to_file(f"Request data: {json.dumps(data, ensure_ascii=False, indent=2)}")
        log_to_file(f"Headers: {_redacted_headers(headers)}")
        try:
            curl_headers = _curl_headers_for_log(headers)
            log_to_file(f"Chat completions curl: curl -i -X POST {curl_headers} '{url}' -d '{json.dumps(data)}'")
        except Exception:
            pass
        
        # Note: method='POST' is implicit when data is provided
        request = urllib.request.Request(url, data=json_data, headers=_with_user_agent(headers))
        request.get_method = lambda: 'POST'
        return request

    def make_chat_request(self, messages, max_tokens=2000, api_type=None):
        """Build a streaming chat request from a full messages[] array.

        Unlike make_api_request, the messages list is forwarded as-is
        (no default system-prompt prepended).  Useful for multi-turn
        conversations where the caller manages the history.
        The api_type parameter is accepted for backwards compatibility but ignored.
        """
        try:
            max_tokens = int(max_tokens)
        except (TypeError, ValueError):
            max_tokens = 2000

        endpoint = str(self.get_config("llm_base_urls", "http://127.0.0.1:5000")).rstrip("/")
        api_key = self._effective_api_token(self.get_config("llm_api_tokens", ""))
        model = str(self.get_config("llm_default_models", ""))

        headers = {"Content-Type": "application/json"}
        endpoint, api_path = self._split_endpoint_api_path(endpoint, True)
        header_name, header_prefix = self._auth_header()
        if api_key:
            headers[header_name] = f"{header_prefix}{api_key}"

        url = endpoint + api_path + "/chat/completions"
        data = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": True,
        }
        if model:
            data["model"] = model

        json_data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=json_data, headers=_with_user_agent(headers))
        request.get_method = lambda: "POST"
        return request

    def extract_content_from_response(self, chunk, api_type="chat"):
        """Extract text content from an OpenAI chat/completions SSE chunk.

        The api_type parameter is accepted for backwards compatibility but ignored
        â€” always uses the chat format (delta.content).
        """
        if "choices" in chunk and len(chunk["choices"]) > 0:
            delta = chunk["choices"][0].get("delta", {})
            return delta.get("content", ""), chunk["choices"][0].get("finish_reason")
        return "", None

    def stream_request(self, request, api_type, append_callback):
        """
        Stream a completion/chat response and append incremental chunks via
        the provided callback.  The HTTP I/O runs in a background thread so
        the LibreOffice UI stays responsive (processEventsToIdle pumped on
        the main thread).
        """
        import queue as _queue

        toolkit = self.ctx.getServiceManager().createInstanceWithContext(
            "com.sun.star.awt.Toolkit", self.ctx
        )
        ssl_context = self.get_ssl_context()
        try:
            request_timeout = int(self.get_config("llm_request_timeout_seconds", 45))
        except Exception:
            request_timeout = 45
        if request_timeout < 5:
            request_timeout = 5

        log_to_file("=== Starting stream request ===")
        log_to_file(f"Request URL: {request.full_url}")
        log_to_file(f"Request timeout: {request_timeout}s")

        _DONE = object()          # sentinel
        _ERROR_401 = object()     # sentinel for auth error
        _ERROR_403 = object()     # sentinel for permission error (token not yet synced)
        chunk_queue = _queue.Queue()

        def _network_thread():
            """Runs in background â€“ reads HTTP stream, pushes chunks."""
            try:
                with self._urlopen(request, context=ssl_context,
                                   timeout=request_timeout) as response:
                    log_to_file(f"Response status: {response.status}")
                    _line_count = 0
                    _data_count = 0
                    for line in response:
                        _line_count += 1
                        try:
                            if line.strip() and line.startswith(b"data: "):
                                _data_count += 1
                                payload = line[len(b"data: "):].decode("utf-8").strip()
                                if payload == "[DONE]":
                                    log_to_file(f"[stream] [DONE] after {_line_count} lines, {_data_count} data")
                                    break
                                chunk = json.loads(payload)
                                content, finish_reason = \
                                    self.extract_content_from_response(chunk, api_type)
                                if _data_count <= 2:
                                    log_to_file(f"[stream] sample chunk keys={list(chunk.keys())} content={content!r} finish={finish_reason}")
                                if content:
                                    chunk_queue.put(content)
                                if finish_reason:
                                    log_to_file(f"[stream] finish_reason={finish_reason} after {_data_count} data chunks")
                                    break
                        except Exception as e:
                            log_to_file(f"Error processing line: {str(e)}")
                            chunk_queue.put(str(e))
                    else:
                        log_to_file(f"[stream] stream ended: {_line_count} lines, {_data_count} data chunks")
            except urllib.error.HTTPError as e:
                try:
                    body = e.read().decode("utf-8")
                except Exception:
                    body = ""
                if e.code == 401 or ("\"401\"" in body or "status\":401" in body
                                     or "code\":401" in body):
                    chunk_queue.put(_ERROR_401)
                elif e.code == 403:
                    chunk_queue.put(_ERROR_403)
                log_to_file(
                    f"ERROR in stream_request: HTTP {e.code} {e.reason} "
                    f"body={body[:2000]}")
            except Exception as e:
                log_to_file(f"ERROR in stream_request: {str(e)}")
            finally:
                chunk_queue.put(_DONE)

        t = threading.Thread(target=_network_thread, daemon=True)
        t.start()

        # Show the thinking widget (plume icon + animated dots)
        self._show_thinking()
        _dots_tick = 0
        _got_first_chunk = False

        # Main-thread loop: drain queue, call callback, keep UI alive
        try:
            while True:
                try:
                    item = chunk_queue.get(timeout=0.05)
                except _queue.Empty:
                    # No data yet â€” animate dots and pump UI events
                    _dots_tick += 1
                    if _dots_tick % 6 == 0:  # ~every 300ms
                        self._update_thinking_dots()
                    try:
                        toolkit.processEventsToIdle()
                    except Exception:
                        pass
                    continue

                if item is _DONE:
                    break
                if item is _ERROR_401:
                    try:
                        self._show_message_and_open_settings(
                            "Token invalide",
                            "Votre token n'est plus valide.\n\n"
                            "Voulez-vous ouvrir les prÃ©fÃ©rences pour le vÃ©rifier ?"
                        )
                    except Exception:
                        pass
                    continue
                if item is _ERROR_403:
                    log_to_file("[stream] 403 received â€” caller should retry after config refresh")
                    continue

                # Close thinking widget on first real chunk
                if not _got_first_chunk:
                    _got_first_chunk = True
                    self._close_thinking()

                append_callback(item)
                try:
                    toolkit.processEventsToIdle()
                except Exception:
                    pass
        finally:
            self._close_thinking()

    #retrieved from https://wiki.documentfoundation.org/Macros/General/IO_to_Screen
    #License: Creative Commons Attribution-ShareAlike 3.0 Unported License,
    #License: The Document Foundation  https://creativecommons.org/licenses/by-sa/3.0/
    #begin sharealike section 
