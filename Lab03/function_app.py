import azure.functions as func
import logging 
import os
import uuid
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from azure.storage.blob import BlobServiceClient, ContentSettings
import logging
from typing import Optional

app = func.FunctionApp()


def extract_text_from_html(html: str) -> str:
    """Clean HTML and return legible text (without scripts and styles)"""
    soup = BeautifulSoup(html, 'lxml')
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    text = soup.get_text(separator='\n')
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)

def looks_like_url_without_scheme(s: str) -> bool:
    """
        A simple heuristic to detect something that looks like a domain/path but lacks a scheme.
        It's not meant to be perfect, just to help provide clearer messages.    
    """
    if not s or " " in s:
        return False
    # We assume that starts with www. o has dot, and doesn't has :// then doesn't has schema
    return (s.startswith("www.") or "." in s) and "://" not in s 


def is_http_url(url: str) -> bool:
    """Validate if has schema http(s) and netloc."""
    try:
        p = urlparse(url)
        return p.scheme in ("http", "https") and bool(p.netloc)
    except Exception:
        return False

 
def fetch_url_sync(url: str) -> Optional[httpx.Response]:
    """
    Fetch URL usando httpx de forma síncrona
    Similar a requests pero con mejores características
    """
    headers = {"User-Agent": "Mozilla/5.0 (compatible; AzureFunctionScraper/1.0)"}
    try:
        # Usar context manager para cerrar automáticamente
        with httpx.Client(
            timeout=20.0,
            headers=headers,
            follow_redirects=True, 
            max_redirects=10, 
            verify=True, # verificar ssl (usar el false para testing)
            http2=True if url.startswith("https") else False # HTTP/2 para HTTPS
        ) as client:
            resp = client.get(url)
            resp.raise_for_status() # Lanza excepción si status no es 2xx
            return resp 
    except httpx.TimeoutException:
        logging.error("Timeout al obtener la URL: %s (20 segundos)", url)
        return None
    except httpx.HTTPStatusError as e:
        logging.error("Error de conexión en URL %s: %s", e.response.status_code, url)
        return None
    except httpx.RequestError as e:
        logging.error("Error de conexión en URL %s: %s", url, str(e))
        return None
    except Exception as e:
        logging.error("Error inesperado al obtener %s: %s", url, str(e))
        return None

@app.queue_trigger(arg_name="azqueue", queue_name="urls",
                               connection="samodul03_STORAGE") 
def scrape_and_store(azqueue: func.QueueMessage):
    raw_bytes = azqueue.get_body()
    # Validamos que sea un mensaje decodificado sin espacios al inicio y al final
    try:
        raw = (raw_bytes.decode("utf-8", errors="replace")).strip()
    except Exception:
        logging.error("It couldn't decode message queue as UTF-8.")
        return
    
    logging.info(f"Mensaje recibido (primeros 100 chars) {raw[:100]}")
    
    # 1. Validación de url
    if not raw:
        logging.warning("Mensaje vacío: se esparaba un URL con http(s). Se omite el procesamiento.")
        return 
    # 2. Validate schema
    if looks_like_url_without_scheme(raw):
        logging.warning(
            "El mensaje parece un URL pero **sin http(s)**. "
            "Enviar con http://... o https:... } | Recibido: %s",
            raw[:100]
        )
        return 
    
    # 3. Validamos que incluya dominio, subdominio, puerto, y credenciales de autenticación
    if not is_http_url(raw):
        logging.warning(
            "Mensaje inválido; se esperaba un URL con esquema https(s). Recibido: %s", 
            raw[:100]
        )
        return 
    
    url = raw
    
    # 4. Download page
    resp = fetch_url_sync(url)
    if resp:
        # Validar contenido 
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if not any(t in ctype for t in ("text/html", "text/plain", "application/xhtml+xml")):
            logging.warning(f"Contenido no HTML (Content-Type={ctype}). Se omite.")
            return
        
        # Limpieza de HTML
        try:
            text = extract_text_from_html(resp.text)
        except Exception as e:
            logging.error(f"Error extrayendo texto de HTML: {str(e)}")
            return
        
        # Almacenamiento en Blob
        try: 
            cons_str = os.environ["samodul03_STORAGE"]
            blob_service = BlobServiceClient.from_connection_string(conn_str=cons_str)
            
            container_name = "scraped"
            container_client = blob_service.get_container_client(container_name)
            
            # Validamos que exitas
            try:
                container_client.create_container()
            except Exception:
                pass 
            
            blob_name = f"{uuid.uuid4()}_page_scraped.txt"
            content_settings = ContentSettings(content_type="text/plain; charset=utf-8")
            container_client.upload_blob(
                name=blob_name,
                data=text.encode("utf-8"),
                overwrite=False,
                content_settings=content_settings
            )
            logging.info(f"Contenido de {url} almacenado en blob: {container_name}/{blob_name}")
        except Exception as e:
            logging.exception(f"Error almacenando en Blob Storage: {str(e)}")
            return
    
            

