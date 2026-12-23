"""
JÁ APLICADA EM 25/11/2026. NÃO RODAR DE NOVO SOZINHA: depois dela a etapa 11 agrupou as demandas; rodar a 10
de novo desfaria o agrupamento (tags por trecho). Se precisar, rode a 10 e em seguida a 11.

ETAPA 10 - Corrige, nas DEMANDAS do legado (tela de Demandas do sistema), só as colunas que estavam erradas.

Uso (na pasta do projeto):
  .venv\\Scripts\\python pipeline\\10_corrigir_demandas_nuvem.py            -> ENSAIO: faz tudo e desfaz (rollback)
  .venv\\Scripts\\python pipeline\\10_corrigir_demandas_nuvem.py --aplicar  -> grava

Decisão do gabinete (25/11/2026): não criar nada novo; só atualizar as colunas que o site já usa.
  - Abertura    = demandas.dt_criacao        -> data de lançamento do sistema legado, às 12:00 (hora local)
  - Data-limite = demandas.dt_limite         -> coluna calculada pelo banco (abertura + qt_prazo_dias); por isso
                                                o prazo vira (data escrita no texto - lançamento) quando a data é
                                                depois do lançamento; senão fica o prazo padrão (10 dias)
  - Conclusão   = demandas.dt_conclusao      -> acompanha a abertura quando era igual à abertura antiga
                                                (mesma regra do "Corrigir data" do sistema)
  - Tags        = demandas_tags_universais   -> regras revistas; a ação (Ação Social, Evento de Bairro...) só fica
                                                como tag quando o trecho não tem outro serviço
  - Categoria   = demandas.id_categoria      -> mesma regra da carga do dev, recalculada com as tags novas
Também remove as 4 colunas que a etapa 7 tinha criado em atendimentos (o site não usa).
Nada é apagado nas demandas; título, status, descrição e histórico não mudam.

Ligação demanda -> trecho do legado: mesmo contato + mesmo texto (a descrição da demanda começa com o texto
do trecho); repetidos são pareados pela data. Confere 1:1 antes de gravar.
"""
import argparse
import importlib.util
import os
import sys
import unicodedata
import uuid

import duckdb
import pandas as pd
from google.cloud.sql.connector import Connector

AQUI = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("carga", os.path.join(AQUI, "04_carregar_cloudsql.py"))
carga = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(carga)

PRIORIDADE_ACAO = ["Evento de Bairro", "Ação Comunitária", "Ação Social", "Ação Liderança A", "Ação Liderança B",
                   "Demanda Liderança C", "Confraternização / Esporte"]
# ordem de precedência das categorias, como nas demandas carregadas pelo dev
ORDEM_CATEGORIA = ["Saúde", "Saúde PET", "Atendimento PET", "Emissão de RG", "Cadastro administrativo",
                   "Cursos", "Ações sociais", "Outras demandas do gabinete"]
CATEGORIA_GRUPO = {"Curso": "Cursos", "Assistência Social": "Ações sociais", "Beleza": "Ações sociais",
                   "Evento / Ação": "Ações sociais", "Educação": "Outras demandas do gabinete"}
SEM_TAG = "Outras demandas do gabinete"
NL2 = chr(10) * 2


def chave(t):
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", default="projeto-homolog")
    ap.add_argument("--instancia", default="gabinete-pg")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    os.environ.pop("CURL_CA_BUNDLE", None)  # variável do instalador do PostgreSQL quebra o TLS do conector

    local = duckdb.connect(carga.DB_LOCAL, read_only=True)
    trechos = local.execute("""
        select s.id_atendimento, g.id_contato, s.ds_texto_atendimento as texto, s.dt_data_texto,
               s.dt_texto_corrigida, s.dt_abertura_atendimento as lancamento
        from main_intermediate.int_atendimentos__segmentos s
        join main_intermediate.int_contatos__grupos g using (id_registro)""").df()
    tags_trecho = local.execute("select id_atendimento, nm_grupo_tag, nm_tag from main_intermediate.int_atendimentos__tags").df()

    senha = carga.gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                         f"--project={a.projeto}")
    con = Connector()
    pg = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="postgres", password=senha, db="gabinete")
    pg.autocommit = False
    cur = pg.cursor()

    def df(sql, cols, *p):
        cur.execute(sql, p)
        return pd.DataFrame(cur.fetchall(), columns=cols)

    try:
        cur.execute("select set_config('app.usuario', 'carga.legado', true)")
        cur.execute("select pg_advisory_xact_lock(hashtextextended('gabinete.carga_legado', 0))")
        cur.execute("set local lock_timeout = '10s'")

        dem = df("""select d.id_demanda, d.id_contato, dd.ds_descricao, (d.dt_criacao at time zone 'America/Sao_Paulo')::date,
                           d.dt_criacao, d.dt_conclusao, d.qt_prazo_dias, d.id_categoria
                    from demandas.demandas d join demandas.demandas_detalhes dd using (id_demanda)
                    where d.cd_origem = 'legado'""",
                 ["id_demanda", "id_contato", "descricao", "abertura_antiga", "dt_criacao", "dt_conclusao", "prazo", "id_categoria"])
        cat = df("select id_categoria, nm_categoria from demandas.categorias", ["id_categoria", "nm_categoria"])
        id_cat = dict(zip(cat.nm_categoria, cat.id_categoria))
        ref = df("select id_tag, nm_grupo_tag, nm_tag from referencia.tags", ["id_tag", "nm_grupo_tag", "nm_tag"])
        id_tag = dict(zip(ref.nm_tag, ref.id_tag))
        grupo_tag = dict(zip(ref.nm_tag, ref.nm_grupo_tag))
        sens = set(df("select id_tag from referencia.tags_sensiveis", ["id_tag"]).id_tag)
        tu = df("select id_tag_universal, nm_tag, cd_grupo_tag, cd_cor, nm_icone, ds_tag from referencia.tags_universais",
                ["id", "nm_tag", "cd_grupo", "cor", "icone", "ds_tag"])
        atuais = df("""select x.id_demanda, x.id_tag_universal from demandas.demandas_tags_universais x
                       join demandas.demandas d using (id_demanda) where d.cd_origem = 'legado'""", ["id_demanda", "id_tu"])

        # ---- 1) demanda -> trecho (1:1)
        norm = lambda s: s.fillna("").str.split(NL2).str[0].str.strip()
        dem["k"] = dem.id_contato + "|" + norm(dem.descricao)
        trechos["k"] = trechos.id_contato + "|" + norm(trechos.texto)
        dem["n"] = dem.sort_values(["abertura_antiga", "id_demanda"]).groupby("k").cumcount()
        trechos["ord"] = trechos.dt_data_texto.fillna(trechos.lancamento)
        trechos["n"] = trechos.sort_values(["ord", "id_atendimento"]).groupby("k").cumcount()
        m = dem.merge(trechos.drop(columns=["id_contato"]), on=["k", "n"], how="left")
        if m.id_atendimento.isna().any() or m.id_atendimento.duplicated().any() or len(m) != len(trechos):
            sys.exit(f"PARADO: ligação demanda->trecho não é 1:1 (sem par {m.id_atendimento.isna().sum()}).")

        # ---- 2) regra de categoria do dev (aprendida dos dados atuais para Pet e Documentação) e conferida
        tu_para_tag = {f"legado-tag-{i}": n for n, i in id_tag.items()}
        atuais["nm_tag"] = atuais.id_tu.map(tu_para_tag)
        base = atuais.merge(dem[["id_demanda", "id_categoria"]], on="id_demanda").merge(cat, on="id_categoria")
        so_uma = base.groupby("id_demanda").filter(lambda g: len(g) == 1)
        cat_por_tag = {}
        for t, g in so_uma.groupby("nm_tag"):
            if grupo_tag.get(t) in ("Pet", "Documentação"):
                cat_por_tag[t] = g.nm_categoria.mode().iloc[0]

        def categoria(tags):
            cands = []
            for t in tags:
                gr = grupo_tag[t]
                if gr.startswith("Saúde"):
                    cands.append("Saúde")
                elif gr in ("Pet", "Documentação"):
                    cands.append(cat_por_tag.get(t, "Saúde PET" if gr == "Pet" else "Emissão de RG"))
                else:
                    cands.append(CATEGORIA_GRUPO.get(gr, SEM_TAG))
            return min(cands, key=ORDEM_CATEGORIA.index) if cands else SEM_TAG

        tags_antigas = atuais.groupby("id_demanda").nm_tag.apply(list)
        teste = dem.assign(prevista=dem.id_demanda.map(lambda d: categoria(tags_antigas.get(d, []))))
        teste = teste.merge(cat, on="id_categoria")
        acerto = (teste.prevista == teste.nm_categoria).mean()
        print(f"  regra de categoria reproduz a carga do dev em {acerto:.1%} das demandas atuais")
        if acerto < 0.97:
            print(teste[teste.prevista != teste.nm_categoria].groupby(["nm_categoria", "prevista"]).size().head(20))
            sys.exit("PARADO: a regra de categoria não reproduz a do dev.")

        # ---- 3) tags novas por trecho: ação vira grupo (sai como tag), só fica se o trecho não tiver outro serviço
        tt = tags_trecho.copy()
        tt["p"] = tt.nm_tag.map({t: i for i, t in enumerate(PRIORIDADE_ACAO)}).fillna(99)
        novas = {}
        for idt, g in tt.groupby("id_atendimento"):
            det = g[g.nm_grupo_tag != "Evento / Ação"].nm_tag.tolist()
            novas[idt] = det if det else g.sort_values("p").nm_tag.head(1).tolist()
        m["tags_novas"] = m.id_atendimento.map(lambda i: sorted(novas.get(i, [])))

        # tags que ainda não existem no catálogo de tags universais
        tu_existentes = set(tu.id)
        estilo = tu.assign(grupo=tu.ds_tag.str.replace("Do sistema legado · ", "", regex=False)).drop_duplicates("grupo").set_index("grupo")
        inseridas_tu = 0
        for t in sorted({t for ts in m.tags_novas for t in ts}):
            i = f"legado-tag-{id_tag[t]}"
            if i in tu_existentes:
                continue
            gr = grupo_tag[t]
            e = estilo.loc[gr] if gr in estilo.index else estilo.loc["Saúde - Procedimento"]
            cur.execute("""insert into referencia.tags_universais (id_tag_universal, nm_tag, cd_grupo_tag, cd_cor,
                               nm_icone, ds_tag, fl_sensivel, cd_origem) values (%s, %s, %s, %s, %s, %s, %s, 'legado')""",
                        (i, t, e.cd_grupo, e.cor, e.icone, f"Do sistema legado · {gr}", id_tag[t] in sens))
            inseridas_tu += 1

        # ---- 4) valores novos por demanda
        m["abertura_nova"] = pd.to_datetime(m.lancamento)
        dias = (pd.to_datetime(m.dt_texto_corrigida) - m.abertura_nova).dt.days
        m["prazo_novo"] = dias.where(dias > 0, 10).fillna(10).astype(int)
        m["cat_nova"] = m.tags_novas.map(lambda ts: id_cat[categoria(ts)])

        cur.execute("""create temp table tmp_dem (id_demanda varchar, dia date, prazo smallint, id_categoria varchar)
                       on commit drop""")
        cur.execute("copy tmp_dem from stdin with (format csv, null '\\N')",
                    stream=carga.csv_de(m[["id_demanda", "abertura_nova", "prazo_novo", "cat_nova"]]
                                        .assign(abertura_nova=m.abertura_nova.dt.date).itertuples(index=False)))
        cur.execute("""update demandas.demandas d set
                         dt_conclusao = case when d.dt_conclusao = d.dt_criacao
                                             then (t.dia + time '12:00') at time zone 'America/Sao_Paulo' else d.dt_conclusao end,
                         dt_criacao   = (t.dia + time '12:00') at time zone 'America/Sao_Paulo',
                         qt_prazo_dias = t.prazo,
                         id_categoria = t.id_categoria
                       from tmp_dem t
                       where d.id_demanda = t.id_demanda and d.cd_origem = 'legado'
                         and (d.dt_criacao, d.qt_prazo_dias, d.id_categoria)
                             is distinct from (((t.dia + time '12:00') at time zone 'America/Sao_Paulo'), t.prazo, t.id_categoria)""")
        dem_atualizadas = cur.rowcount

        # ---- 5) tags da demanda: tira as que saíram, insere as que entraram (as que continuam não mudam)
        quer = pd.DataFrame([(r.id_demanda, r.id_contato, f"legado-tag-{id_tag[t]}")
                             for r in m.itertuples() for t in r.tags_novas], columns=["id_demanda", "id_contato", "id_tu"])
        cur.execute("create temp table tmp_tg (id_demanda varchar, id_contato varchar, id_tu varchar) on commit drop")
        cur.execute("copy tmp_tg from stdin with (format csv, null '\\N')", stream=carga.csv_de(quer.itertuples(index=False)))
        cur.execute("""delete from demandas.demandas_tags_universais x
                       using demandas.demandas d
                       where d.id_demanda = x.id_demanda and d.cd_origem = 'legado' and x.cd_origem = 'legado'
                         and not exists (select 1 from tmp_tg t where t.id_demanda = x.id_demanda and t.id_tu = x.id_tag_universal)""")
        tags_removidas = cur.rowcount
        faltam = df("""select t.id_demanda, t.id_contato, t.id_tu from tmp_tg t
                       where not exists (select 1 from demandas.demandas_tags_universais x
                                         where x.id_demanda = t.id_demanda and x.id_tag_universal = t.id_tu)""",
                    ["id_demanda", "id_contato", "id_tu"])
        faltam.insert(0, "id", [str(uuid.uuid4()) for _ in range(len(faltam))])
        cur.execute("create temp table tmp_ins (id varchar, id_demanda varchar, id_contato varchar, id_tu varchar) on commit drop")
        cur.execute("copy tmp_ins from stdin with (format csv, null '\\N')", stream=carga.csv_de(faltam.itertuples(index=False)))
        cur.execute("""insert into demandas.demandas_tags_universais (id_demanda_tag, id_demanda, id_contato, id_tag_universal,
                           cd_origem, dt_criacao)
                       select t.id, t.id_demanda, t.id_contato, t.id_tu, 'legado', d.dt_criacao
                       from tmp_ins t join demandas.demandas d using (id_demanda)""")
        tags_inseridas = cur.rowcount

        # ---- 6) remove as colunas criadas na etapa 7 (o site não usa; decisão de não criar nada novo)
        for sql in ("alter table atendimentos.atendimentos drop column if exists dt_limite_atendimento",
                    "alter table atendimentos.atendimentos_tags drop column if exists dt_tag",
                    "alter table atendimentos.atendimentos_tags drop column if exists dt_limite_tag",
                    "alter table atendimentos.atendimentos_tags drop column if exists nm_acao"):
            cur.execute(sql)

        # ---- 7) conferências
        conf = df("""select count(*) filter (where (d.dt_criacao at time zone 'America/Sao_Paulo')::date <> t.dia),
                            count(*) filter (where d.qt_prazo_dias <> t.prazo),
                            count(*) filter (where d.id_categoria <> t.id_categoria),
                            count(*) filter (where d.dt_limite <> t.dia + t.prazo::int)
                     from demandas.demandas d join tmp_dem t using (id_demanda)""", ["abertura", "prazo", "categoria", "limite"])
        tg_nuvem = df("""select x.id_demanda, x.id_tag_universal from demandas.demandas_tags_universais x
                         join demandas.demandas d using (id_demanda) where d.cd_origem = 'legado'""", ["id_demanda", "id_tu"])
        dif_tags = len(set(map(tuple, tg_nuvem.values)) ^ set(map(tuple, quer[["id_demanda", "id_tu"]].values)))
        sistema = df("select count(*) from demandas.demandas where cd_origem = 'sistema'", ["n"]).n[0]
        caso = m[m.id_demanda == "00000000-0000-0000-0000-000000000001"]

        print(f"\n{'APLICANDO' if a.aplicar else 'ENSAIO (nada fica gravado)'} em {a.projeto}")
        print(f"  demandas do legado: {len(m)} | atualizadas: {dem_atualizadas} | do sistema (não tocadas): {sistema}")
        print(f"  tags: removidas {tags_removidas} | inseridas {tags_inseridas} | tags novas no catálogo universal: {inseridas_tu}")
        print(f"  com data-limite pelo texto: {(m.prazo_novo != 10).sum()} | categoria mudou: {(m.cat_nova != m.id_categoria).sum()}")
        if len(caso):
            r = caso.iloc[0]
            print(f"  caso da imagem: abertura {r.abertura_nova:%d/%m/%Y} | limite {(r.abertura_nova + pd.Timedelta(days=int(r.prazo_novo))):%d/%m/%Y} | tags {r.tags_novas}")
        ok = conf.iloc[0].sum() == 0 and dif_tags == 0
        print(f"  conferência (diferenças abertura/prazo/categoria/limite): {conf.iloc[0].tolist()} | tags diferentes: {dif_tags} | {'OK' if ok else 'DIVERGE'}")
        if not ok:
            raise RuntimeError("conferência divergente")
        if a.aplicar:
            pg.commit(); print("  GRAVADO.")
        else:
            pg.rollback(); print("  desfeito (ensaio). Para gravar: --aplicar")
    except BaseException:
        pg.rollback()
        print("  nada foi gravado (rollback).")
        raise
    finally:
        pg.close(); con.close()


if __name__ == "__main__":
    main()
