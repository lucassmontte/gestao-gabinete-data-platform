"""Teste ponta a ponta do serviço de arquivos: sem token, envio, conferência, download, sobrescrita, exclusão.
Usa um arquivo de teste em arquivo_pasta/teste-servico/<aleatório>.txt e apaga no fim. Não imprime o token."""
import json, os, secrets, subprocess, urllib.request

G = os.path.join(os.environ["LOCALAPPDATA"], "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
P = "projeto-homolog"
run = lambda *a: subprocess.run([G, *a, f"--project={P}"], capture_output=True, text=True).stdout.strip()
URL = run("run", "services", "describe", "gabinete-arquivos", "--region=southamerica-east1", "--format=value(status.url)")
TOKEN = run("secrets", "versions", "access", "latest", "--secret=arquivos-servico-token")


def req(url, metodo="GET", corpo=None, cab=None):
    r = urllib.request.Request(url, data=corpo, method=metodo, headers=cab or {})
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def api(rota, dados, token=TOKEN):
    s, b = req(f"{URL}/{rota}", "POST", json.dumps(dados).encode(),
               {"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    return s, (json.loads(b) if s == 200 else b[:120])


caminho = f"arquivo_pasta/teste-servico/{secrets.token_hex(6)}.txt"
conteudo = b"teste do servico de arquivos do gabinete"
print("serviço:", URL)
print("sem token          ->", api("objeto", {"caminho": caminho}, token="errado")[0], "(esperado 401)")
print("caminho inválido   ->", api("objeto", {"caminho": "../segredo.txt"})[0], "(esperado 400)")
print("acima do limite    ->", api("url-envio", {"caminho": caminho, "tipo_mime": "text/plain", "qt_bytes": 30 * 2**20})[0], "(esperado 400)")
s, e = api("url-envio", {"caminho": caminho, "tipo_mime": "text/plain", "qt_bytes": len(conteudo)})
print("url de envio       ->", s)
print("envio (PUT)        ->", req(e["url"], "PUT", conteudo, e["cabecalhos"])[0], "(esperado 200)")
print("reenvio mesmo nome ->", req(e["url"], "PUT", conteudo, e["cabecalhos"])[0], "(esperado 412: não sobrescreve)")
s, o = api("objeto", {"caminho": caminho})
print("conferência        ->", o.get("existe"), o.get("qt_bytes"), "bytes")
s, dl = api("url-download", {"caminho": caminho, "nm_arquivo": "Termo LGPD.txt"})
st, corpo = req(dl["url"])
print("download           ->", st, "conteúdo igual" if corpo == conteudo else "CONTEÚDO DIFERENTE")
print("listar             ->", len(api("listar", {"prefixo": "arquivo_pasta/teste-servico/"})[1]["objetos"]), "objeto(s)")
print("excluir            ->", api("excluir", {"caminho": caminho})[1])
print("depois de excluir  ->", api("objeto", {"caminho": caminho})[1])
print("download expirado/apagado ->", req(dl["url"])[0], "(esperado 404)")
