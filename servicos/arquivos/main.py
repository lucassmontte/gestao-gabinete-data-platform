"""
Serviço de arquivos do gabinete (Cloud Run) - gera URLs assinadas do bucket de anexos SEM chave de conta de serviço.

Roda com a identidade da conta storage-anexos (anexada ao Cloud Run). A assinatura V4 é feita pelo próprio Google
(IAM Credentials signBlob), então não existe chave JSON nem HMAC. A organização proíbe essas chaves
(iam.disableServiceAccountKeyCreation).

Quem chama: só o back-end do sistema, com "Authorization: Bearer <TOKEN>" (segredo arquivos-servico-token).
A autorização de QUEM pode ver QUAL arquivo é do back-end (ele consulta o banco antes de pedir a URL).
Este serviço só garante: token válido, caminho no padrão, tamanho máximo e URLs curtas.

Rotas (todas POST, corpo JSON):
  /url-envio      {caminho, tipo_mime, qt_bytes}     -> {url, metodo:"PUT", cabecalhos, expira_em_s}
  /url-download   {caminho, nm_arquivo?, minutos?}   -> {url, expira_em_s}
  /objeto         {caminho}                          -> {existe, qt_bytes, ds_crc32c, tipo_mime, geracao}
  /excluir        {caminho}                          -> {excluido}   (idempotente: já não existia = true)
  /listar         {prefixo?, pagina?}                -> {objetos:[{caminho, qt_bytes, dt_atualizacao}], proxima_pagina}
"""
import hmac
import os
import re
from datetime import timedelta

import google.auth
from flask import Flask, abort, jsonify, request
from google.api_core.exceptions import NotFound
from google.auth.transport import requests as greq
from google.cloud import storage

BUCKET = os.environ["BUCKET"]
SA_EMAIL = os.environ["SA_EMAIL"]
TOKEN = os.environ["TOKEN"].strip()

FINALIDADES = ("anexo_demanda", "documento_oficio", "termo_lgpd", "foto_contato", "arquivo_pasta", "logo_gabinete")
# <finalidade>/<id do dono>/<id do arquivo>.<ext>  (ids gerados pelo back-end; nada de nome ou CPF no caminho)
CAMINHO = re.compile(r"^(%s)/[A-Za-z0-9_-]{1,40}/[A-Za-z0-9_-]{1,40}\.[a-z0-9]{1,8}$" % "|".join(FINALIDADES))
MAX_BYTES = {"arquivo_pasta": 20 * 1024 * 1024}
MAX_BYTES_PADRAO = 10 * 1024 * 1024
MIN_ENVIO = 10
MIN_DOWNLOAD_PADRAO, MIN_DOWNLOAD_MAX = 5, 15

app = Flask(__name__)
cliente = storage.Client()
bucket = cliente.bucket(BUCKET)
credenciais, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])


def _token_acesso():
    if not credenciais.valid:
        credenciais.refresh(greq.Request())
    return credenciais.token


def _assinar(blob, **kw):
    return blob.generate_signed_url(version="v4", service_account_email=SA_EMAIL, access_token=_token_acesso(), **kw)


def _corpo():
    if not hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {TOKEN}"):
        abort(401)
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        abort(400, "corpo JSON obrigatório")
    return dados


def _caminho(dados):
    c = dados.get("caminho", "")
    if not isinstance(c, str) or not CAMINHO.match(c):
        abort(400, "caminho fora do padrão <finalidade>/<id do dono>/<id do arquivo>.<ext>")
    return c


@app.post("/url-envio")
def url_envio():
    d = _corpo()
    c = _caminho(d)
    tipo, qt = d.get("tipo_mime"), d.get("qt_bytes")
    limite = MAX_BYTES.get(c.split("/")[0], MAX_BYTES_PADRAO)
    if not isinstance(tipo, str) or not re.fullmatch(r"[\w.+-]+/[\w.+-]+", tipo):
        abort(400, "tipo_mime inválido")
    if not isinstance(qt, int) or not 0 < qt <= limite:
        abort(400, f"qt_bytes deve estar entre 1 e {limite}")
    cab = {"Content-Type": tipo, "x-goog-if-generation-match": "0",  # não sobrescreve objeto existente
           "x-goog-content-length-range": f"{qt},{qt}"}             # só aceita exatamente o tamanho declarado
    url = _assinar(bucket.blob(c), method="PUT", expiration=timedelta(minutes=MIN_ENVIO), content_type=tipo,
                   headers={k: v for k, v in cab.items() if k != "Content-Type"})
    return jsonify(url=url, metodo="PUT", cabecalhos=cab, expira_em_s=MIN_ENVIO * 60)


@app.post("/url-download")
def url_download():
    d = _corpo()
    c = _caminho(d)
    minutos = d.get("minutos", MIN_DOWNLOAD_PADRAO)
    if not isinstance(minutos, int) or not 1 <= minutos <= MIN_DOWNLOAD_MAX:
        abort(400, f"minutos entre 1 e {MIN_DOWNLOAD_MAX}")
    nome = re.sub(r'[^\w .()-]', "_", str(d.get("nm_arquivo") or c.rsplit("/", 1)[1]))[:150]
    url = _assinar(bucket.blob(c), method="GET", expiration=timedelta(minutes=minutos),
                   response_disposition=f'attachment; filename="{nome}"')
    return jsonify(url=url, expira_em_s=minutos * 60)


@app.post("/objeto")
def objeto():
    c = _caminho(_corpo())
    b = bucket.get_blob(c)
    if b is None:
        return jsonify(existe=False)
    return jsonify(existe=True, qt_bytes=b.size, ds_crc32c=b.crc32c, tipo_mime=b.content_type, geracao=str(b.generation))


@app.post("/excluir")
def excluir():
    c = _caminho(_corpo())
    try:
        bucket.blob(c).delete()
    except NotFound:
        pass
    return jsonify(excluido=True)


@app.post("/listar")
def listar():
    d = _corpo()
    prefixo = d.get("prefixo") or ""
    if prefixo and not re.fullmatch(r"(%s)(/[A-Za-z0-9_-]{1,40}/?)?" % "|".join(FINALIDADES), prefixo):
        abort(400, "prefixo inválido")
    it = cliente.list_blobs(BUCKET, prefix=prefixo or None, max_results=1000, page_token=d.get("pagina") or None)
    pagina = next(it.pages)
    objs = [{"caminho": b.name, "qt_bytes": b.size, "dt_atualizacao": b.updated.isoformat()} for b in pagina]
    return jsonify(objetos=objs, proxima_pagina=it.next_page_token)


@app.get("/saude")
def saude():
    return jsonify(ok=True)
