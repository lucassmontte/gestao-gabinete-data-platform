"""
ETAPA 6 - Aplica o pacote do dev (01_estrutura .. 04_login_app) no Cloud SQL, com as decisões do gabinete (22/11/2026):
  - 01: as 9 categorias de demanda (bloco opcional descomentado);
  - 02: texto dos atendimentos e observações dos contatos omitidos do histórico (gatilhos opcionais descomentados);
  - tag "Carteira (idoso / autismo / PCD)" marcada como sensível;
  - senha do app_gabinete_srv gerada aqui, enviada ao banco já cifrada (SCRAM, como o \\password do psql)
    e gravada no segredo cloudsql-gabinete-pg-app-srv, com leitura para o dev.

Uso: .venv\\Scripts\\python pipeline\\06_aplicar_pacote_dev.py --projeto projeto-homolog --pacote <pasta do pacote>
Cada arquivo roda numa transação própria; se um falhar, nada dele fica gravado (pode rodar de novo).
"""
import argparse, base64, hashlib, hmac, importlib.util, os, re, secrets, string, subprocess, sys

from google.cloud.sql.connector import Connector

AQUI = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("carga", os.path.join(AQUI, "04_carregar_cloudsql.py"))
carga = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(carga)
DEV = "user:dev@exemplo.com"
SEGREDO_SRV = "cloudsql-gabinete-pg-app-srv"


def ajustar(arq, sql):
    if arq == "01_estrutura.sql":
        bloco = re.search(r"(?ms)^-- insert into demandas\.categorias.*?\(gen_random_uuid\(\)::text, 'Outras demandas do gabinete'.*?;\s*$", sql)
        if not bloco:
            sys.exit("01: bloco das categorias não encontrado")
        sql = sql.replace(bloco.group(0), re.sub(r"(?m)^-- ?", "", bloco.group(0)))
    if arq == "02_funcoes.sql":
        n = 0
        for alvo in ("atendimentos.atendimentos", "cadastro.contatos"):
            pad = re.compile(r"(?m)^-- (create or replace trigger tg_auditoria after insert or update or delete on "
                             + re.escape(alvo) + r")\n--( +for each row execute function auditoria\.fn_registrar_alteracao\([^)]*\);)")
            sql, k = pad.subn(r"\1\n\2", sql)
            n += k
        if n != 2:
            sys.exit("02: gatilhos opcionais não encontrados")
    return re.sub(r"(?m)^(begin|commit);\s*$", "", sql)


def scram(senha):
    sal = os.urandom(16)
    salgada = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, 4096)
    ck = hmac.new(salgada, b"Client Key", "sha256").digest()
    sk = hmac.new(salgada, b"Server Key", "sha256").digest()
    b = lambda x: base64.b64encode(x).decode()
    return f"SCRAM-SHA-256$4096:{b(sal)}${b(hashlib.sha256(ck).digest())}:{b(sk)}"


def avisos(pg, rotulo):
    for n in list(pg.notices):
        sev = n.get(b"V", n.get(b"S", b"")).decode()
        print(f"   [{rotulo}] {sev}: {n.get(b'M', b'').decode()}")
    pg.notices.clear()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", required=True)
    ap.add_argument("--pacote", required=True)
    ap.add_argument("--instancia", default="gabinete-pg")
    a = ap.parse_args()
    G = carga.GCLOUD

    senha_pg = carga.gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                            f"--project={a.projeto}")
    con = Connector()
    pg = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="postgres", password=senha_pg, db="gabinete")
    pg.autocommit = False
    cur = pg.cursor()

    for arq in ("01_estrutura.sql", "02_funcoes.sql", "03_permissoes.sql", "04_login_app.sql"):
        cur.execute("select to_regclass('demandas.categorias') is not null")
        if arq == "01_estrutura.sql" and cur.fetchone()[0]:
            print("01 já aplicado antes: pulando")
            pg.rollback(); continue
        sql = ajustar(arq, open(os.path.join(a.pacote, arq), encoding="utf-8").read())
        try:
            for c in carga.comandos(sql):
                cur.execute(c)
            avisos(pg, arq)
            pg.commit()
            print(f"OK {arq} aplicado")
        except Exception as e:
            pg.rollback()
            sys.exit(f"!! {arq} falhou, nada dele foi gravado: {e}")

    # tag Carteira sensível
    cur.execute("select set_config('app.usuario', 'implantacao.gcp', true)")
    cur.execute("""insert into referencia.tags_sensiveis (id_tag)
                   select id_tag from referencia.tags where nm_tag ilike 'Carteira (idoso%'
                   on conflict do nothing""")
    pg.commit()
    cur.execute("select count(*) from referencia.tags_sensiveis"); print("tags sensíveis:", cur.fetchone()[0])
    cur.execute("select count(*) from demandas.categorias"); print("categorias de demanda:", cur.fetchone()[0])

    # conferências do dev
    cur.execute("""select n.nspname || '.' || r.relname from pg_attribute a
         join pg_class r on r.oid = a.attrelid and r.relkind = 'r' join pg_namespace n on n.oid = r.relnamespace
        where a.attname = 'id_contato' and not a.attisdropped
          and n.nspname not in ('pg_catalog', 'information_schema', 'auditoria', 'lgpd')
          and position(n.nspname || '.' || r.relname in pg_get_functiondef('lgpd.eliminar_titular(text,text,text,text)'::regprocedure)) = 0
          and not exists (select 1 from pg_constraint k where k.conrelid = r.oid and k.contype = 'f' and k.confdeltype = 'c'
                 and k.confrelid in ('cadastro.contatos'::regclass, 'demandas.demandas'::regclass) and a.attnum = any (k.conkey))""")
    print("02 - tabelas que a eliminação LGPD não alcança (esperado vazio):", [r[0] for r in cur.fetchall()])
    cur.execute("""select pg_has_role('app_gabinete_srv', 'cloudsqlsuperuser', 'member'),
        (select rolcreaterole or rolcreatedb from pg_roles where rolname = 'app_gabinete_srv'),
        has_database_privilege('app_gabinete_srv', current_database(), 'CREATE'),
        has_schema_privilege('app_gabinete_srv', 'public', 'CREATE'),
        has_table_privilege('app_gabinete_srv', 'sistema.eventos', 'UPDATE'),
        has_table_privilege('app_gabinete_srv', 'demandas.demandas', 'INSERT'),
        has_function_privilege('app_gabinete_srv', 'lgpd.eliminar_titular(text,text,text,text)', 'EXECUTE')""")
    print("04 - conferência (esperado f,f,f,f,f,t,t):", ",".join("t" if v else "f" for v in cur.fetchone()))
    cur.execute("select datname, pg_get_userbyid(datdba) from pg_database where datname = current_database()")
    print("04 - dono do banco:", cur.fetchone())
    cur.execute("""select 'objeto', c.oid::regclass::text from pg_class c where c.relowner = 'app_gabinete'::regrole
        union all select 'função', p.oid::regprocedure::text from pg_proc p where p.proowner = 'app_gabinete'::regrole
        union all select 'schema', n.nspname::text from pg_namespace n where n.nspowner = 'app_gabinete'::regrole
        union all select 'tipo', t.oid::regtype::text from pg_type t where t.typowner = 'app_gabinete'::regrole and t.typrelid = 0
        union all select 'privilégio padrão', defaclnamespace::regnamespace::text from pg_default_acl where defaclrole = 'app_gabinete'::regrole
        union all select 'concessão de papel', roleid::regrole::text from pg_auth_members where grantor = 'app_gabinete'::regrole""")
    print("04 - antes da troca, objetos do login antigo (esperado vazio):", cur.fetchall())
    pg.rollback()

    # senha do app_gabinete_srv
    senha = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
    cur.execute(f"alter role app_gabinete_srv password '{scram(senha)}'")
    pg.commit()
    pg.close()

    teste = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="app_gabinete_srv", password=senha, db="gabinete")
    tc = teste.cursor()
    tc.execute("select current_user, (select count(*) from cadastro.contatos), (select count(*) from demandas.categorias)")
    print("login novo testado:", tc.fetchone())
    teste.close(); con.close()

    def g(*args, entrada=None, ok_erro=None):
        r = subprocess.run([G, *args, f"--project={a.projeto}"], input=entrada, capture_output=True)
        if r.returncode and not (ok_erro and ok_erro in r.stderr.decode(errors="replace")):
            sys.exit(f"gcloud falhou: {args[:3]}\n{r.stderr.decode(errors='replace')}")
    g("secrets", "create", SEGREDO_SRV, "--replication-policy=user-managed", "--locations=southamerica-east1",
      "--labels=uso=cloudsql", ok_erro="already exists")
    g("secrets", "versions", "add", SEGREDO_SRV, "--data-file=-", entrada=senha.encode())
    g("secrets", "add-iam-policy-binding", SEGREDO_SRV, f"--member={DEV}", "--role=roles/secretmanager.secretAccessor")
    print(f"senha gravada no segredo {SEGREDO_SRV}, leitura liberada para o dev")


if __name__ == "__main__":
    main()
