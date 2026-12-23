"""
JÁ APLICADA EM 25/11/2026 - NÃO RODAR DE NOVO: ela cria colunas novas, que depois foram removidas pela etapa 10
(decisão do gabinete: não criar nada novo; a tela de Demandas foi corrigida direto pela etapa 10).

ETAPA 7 - Atualiza na nuvem os atendimentos do legado com as regras de 25/11/2026 (sem recarregar nada).

Uso (na pasta do projeto):
  .venv\\Scripts\\python pipeline\\07_atualizar_atendimentos_nuvem.py            -> ENSAIO: faz tudo e desfaz (rollback)
  .venv\\Scripts\\python pipeline\\07_atualizar_atendimentos_nuvem.py --aplicar  -> grava

O que muda (decisões do gabinete de 25/11/2026):
  - datas próximas do mesmo registro (até 30 dias da 1ª data) viram 1 atendimento; o atendimento agrupado
    mantém o id do trecho mais antigo, e os trechos absorvidos (só cd_origem = 'legado') são removidos;
  - dt_atendimento = abertura (data de lançamento do legado); coluna nova dt_limite_atendimento;
  - tags: regras revistas; cada tag com a data do seu serviço (colunas novas dt_tag e dt_limite_tag) e a
    ação/evento a que pertence (coluna nova nm_acao, que a tela usa como grupo);
  - tags novas entram em referencia.tags (as de saúde também em referencia.tags_sensiveis); as que saíram das
    regras ficam com fl_ativo = false (não são apagadas).

Combinado com o dev (00_LEIA do pacote), respeitado aqui:
  - toda a atualização numa transação, com app.usuario = 'carga.legado' e a trava consultiva da carga;
  - nunca toca em linhas cd_origem = 'sistema'; só remove linhas 'legado' que o sistema não usa (FK restrict
    do complemento recusa o resto); pula ids de cadastro.exclusoes_legado e titulares eliminados;
  - upsert com "where ... is distinct from", para não gerar alteração sem mudança;
  - tags do legado: chave (id_atendimento, id_tag), a mesma restrição única da tabela; quando a mesma tag
    aparece em duas datas do mesmo atendimento, fica 1 linha com a data mais recente.
Credenciais: login gcloud (ADC) + senha do postgres no Secret Manager. Nada é impresso além de contagens.
"""
import argparse
import importlib.util
import os
import sys

import duckdb
from google.cloud.sql.connector import Connector

AQUI = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("carga", os.path.join(AQUI, "04_carregar_cloudsql.py"))
carga = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(carga)
A, C, I = "main_atendimentos", "main_config", "main_intermediate"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", default="projeto-homolog")
    ap.add_argument("--instancia", default="gabinete-pg")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem isso é só ensaio, com rollback)")
    a = ap.parse_args()
    # a variável do instalador do PostgreSQL troca a lista de certificados e quebra o TLS do conector
    os.environ.pop("CURL_CA_BUNDLE", None)

    local = duckdb.connect(carga.DB_LOCAL, read_only=True)
    atend = local.execute(f"""
        select id_atendimento, id_contato, dt_abertura_atendimento, dt_limite_atendimento, cd_precisao_data,
               ds_texto_atendimento, id_registro, nr_atendimento,
               case when length(ds_data_original) > 40 then left(ds_data_original, 39) || '…' else ds_data_original end,
               dt_abertura_atendimento
        from {A}.atendimentos""").fetchall()
    # 1 linha por (atendimento, tag): a data mais recente; menções somadas; ação da linha mais recente
    tags = local.execute(f"""
        select id_atendimento, nm_tag_cadastro, sum(qt_mencoes)::smallint,
               max(dt_tag), max(dt_limite_tag),
               arg_max(nm_acao, coalesce(dt_tag, date '1900-01-01')),
               min(id_atendimento_tag)
        from {A}.atendimentos_tags group by 1, 2""").fetchall()
    trechos = {r[0] for r in local.execute(f"select id_atendimento from {I}.int_atendimentos__segmentos").fetchall()}
    regras = local.execute(f"select distinct nm_grupo_tag, nm_tag from {C}.regras_tags").fetchall()

    senha = carga.gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                         f"--project={a.projeto}")
    con = Connector()
    pg = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="postgres", password=senha, db="gabinete")
    pg.autocommit = False
    cur = pg.cursor()

    def um(sql, *p):
        cur.execute(sql, p)
        return cur.fetchone()[0]

    try:
        cur.execute("select set_config('app.usuario', 'carga.legado', true)")
        cur.execute("select pg_advisory_xact_lock(hashtextextended('gabinete.carga_legado', 0))")
        cur.execute("set local lock_timeout = '10s'")

        sistema_antes = (um("select count(*) from atendimentos.atendimentos where cd_origem = 'sistema'"),
                         um("select count(*) from atendimentos.atendimentos_tags where cd_origem = 'sistema'"))
        cur.execute("select id_atendimento from atendimentos.atendimentos where cd_origem = 'legado'")
        nuvem = {r[0] for r in cur.fetchall()}
        if not nuvem <= trechos:
            sys.exit(f"PARADO: {len(nuvem - trechos)} atendimentos do legado na nuvem sem par na base local.")

        # 1) estrutura: só colunas novas (nada é apagado nem muda de tipo)
        for sql in (
            "alter table atendimentos.atendimentos add column if not exists dt_limite_atendimento date",
            "comment on column atendimentos.atendimentos.dt_limite_atendimento is "
            "'Legado: última data escrita no atendimento, só quando é depois do lançamento (dt_atendimento = abertura = lançamento). Regra de 25/11/2026.'",
            "alter table atendimentos.atendimentos_tags add column if not exists dt_tag date",
            "alter table atendimentos.atendimentos_tags add column if not exists dt_limite_tag date",
            "alter table atendimentos.atendimentos_tags add column if not exists nm_acao varchar(60)",
            "comment on column atendimentos.atendimentos_tags.dt_tag is 'Legado: data do serviço escrita no texto.'",
            "comment on column atendimentos.atendimentos_tags.dt_limite_tag is 'Legado: dt_tag só quando é depois do lançamento.'",
            "comment on column atendimentos.atendimentos_tags.nm_acao is "
            "'Ação/evento do trecho (Ação Social, Evento de Bairro...). A tela mostra como grupo da tag; vazio = grupo da própria tag.'",
        ):
            cur.execute(sql)

        # 2) tags: novas entram; as que saíram das regras ficam inativas
        cur.execute("select nm_tag, nm_grupo_tag from referencia.tags")
        existentes = dict(cur.fetchall())
        prox = um("select coalesce(max(id_tag), 0) from referencia.tags")
        novas = []
        for grupo, tag in sorted(regras):
            if tag not in existentes:
                prox += 1
                cur.execute("insert into referencia.tags (id_tag, nm_grupo_tag, nm_tag, fl_ativo) values (%s, %s, %s, true)",
                            (prox, grupo, tag))
                novas.append((prox, grupo, tag))
            elif existentes[tag] != grupo:
                sys.exit(f"PARADO: a tag '{tag}' mudaria de grupo ({existentes[tag]} -> {grupo}).")
        nomes = {t for _, t in regras}
        cur.execute("update referencia.tags set fl_ativo = (nm_tag = any(%s)) where fl_ativo is distinct from (nm_tag = any(%s))",
                    (list(nomes), list(nomes)))
        inativadas = cur.rowcount
        cur.execute("""select pg_get_constraintdef(oid) from pg_constraint
                       where conrelid = 'referencia.tags_sensiveis'::regclass and contype = 'c'""")
        origem_sens = "legado" if any("legado" in r[0] for r in cur.fetchall()) else "sistema"
        sens = [i for i, g, _ in novas if g.startswith("Saúde")]
        for i in sens:
            cur.execute("insert into referencia.tags_sensiveis (id_tag, cd_origem) values (%s, %s) on conflict do nothing",
                        (i, origem_sens))

        # 3) dados locais em tabelas temporárias
        cur.execute("""create temp table tmp_atend (id_atendimento varchar, id_contato varchar, dt_atendimento date,
                       dt_limite_atendimento date, cd_precisao_data varchar, ds_texto_atendimento text, id_registro_legado varchar,
                       nr_atendimento_legado smallint, ds_data_original varchar, dt_lancamento_legado date) on commit drop""")
        cur.execute("copy tmp_atend from stdin with (format csv, null '\\N')", stream=carga.csv_de(atend))
        cur.execute("""create temp table tmp_tags (id_atendimento varchar, nm_tag varchar, qt_mencoes smallint, dt_tag date,
                       dt_limite_tag date, nm_acao varchar, id_atendimento_tag varchar) on commit drop""")
        cur.execute("copy tmp_tags from stdin with (format csv, null '\\N')", stream=carga.csv_de(tags))
        # pula o que foi apagado aqui (LGPD / exclusão no sistema)
        cur.execute("""delete from tmp_atend t where t.id_atendimento in (select id_registro from cadastro.exclusoes_legado
                                                                         where nm_tabela = 'atendimentos.atendimentos')
                          or t.id_contato in (select id_registro from cadastro.exclusoes_legado where nm_tabela = 'cadastro.contatos')
                          or t.id_atendimento not in (select id_atendimento from atendimentos.atendimentos)""")
        pulados = cur.rowcount
        cur.execute("delete from tmp_tags where id_atendimento not in (select id_atendimento from tmp_atend)")

        # 4) atendimentos agrupados: atualiza só linhas do legado, só o que mudou
        cur.execute("""update atendimentos.atendimentos a set
                         dt_atendimento = t.dt_atendimento, dt_limite_atendimento = t.dt_limite_atendimento,
                         cd_precisao_data = t.cd_precisao_data, ds_texto_atendimento = t.ds_texto_atendimento,
                         nr_atendimento_legado = t.nr_atendimento_legado, ds_data_original = t.ds_data_original
                       from tmp_atend t
                       where a.id_atendimento = t.id_atendimento and a.cd_origem = 'legado'
                         and (a.dt_atendimento, a.dt_limite_atendimento, a.cd_precisao_data, a.ds_texto_atendimento,
                              a.nr_atendimento_legado, a.ds_data_original)
                             is distinct from
                             (t.dt_atendimento, t.dt_limite_atendimento, t.cd_precisao_data, t.ds_texto_atendimento,
                              t.nr_atendimento_legado, t.ds_data_original)""")
        atualizados = cur.rowcount

        # 5) trechos absorvidos pelos grupos: só legado, só os que conhecemos (as tags vão junto, FK cascade)
        cur.execute("""delete from atendimentos.atendimentos a
                       where a.cd_origem = 'legado'
                         and a.id_atendimento = any(%s)
                         and a.id_atendimento not in (select id_atendimento from tmp_atend)""", (sorted(trechos),))
        removidos = cur.rowcount

        # 6) tags do legado por (id_atendimento, id_tag): atualiza/insere e tira as que as regras não dão mais
        cur.execute("""create temp table tmp_tags_id on commit drop as
                       select t.*, r.id_tag from tmp_tags t join referencia.tags r using (nm_tag)""")
        sem_id = um("select count(*) from tmp_tags t where not exists (select 1 from referencia.tags r where r.nm_tag = t.nm_tag)")
        if sem_id:
            sys.exit(f"PARADO: {sem_id} linhas de tag sem tag correspondente no cadastro.")
        cur.execute("""delete from atendimentos.atendimentos_tags x
                       where x.cd_origem = 'legado'
                         and x.id_atendimento in (select id_atendimento from tmp_atend)
                         and not exists (select 1 from tmp_tags_id t where t.id_atendimento = x.id_atendimento and t.id_tag = x.id_tag)""")
        tags_removidas = cur.rowcount
        cur.execute("""update atendimentos.atendimentos_tags x set
                         qt_mencoes = t.qt_mencoes, dt_tag = t.dt_tag, dt_limite_tag = t.dt_limite_tag, nm_acao = t.nm_acao
                       from tmp_tags_id t
                       where x.id_atendimento = t.id_atendimento and x.id_tag = t.id_tag and x.cd_origem = 'legado'
                         and (x.qt_mencoes, x.dt_tag, x.dt_limite_tag, x.nm_acao)
                             is distinct from (t.qt_mencoes, t.dt_tag, t.dt_limite_tag, t.nm_acao)""")
        tags_atualizadas = cur.rowcount
        cur.execute("""insert into atendimentos.atendimentos_tags
                         (id_atendimento_tag, id_atendimento, id_tag, qt_mencoes, cd_origem, dt_tag, dt_limite_tag, nm_acao)
                       select t.id_atendimento_tag, t.id_atendimento, t.id_tag, t.qt_mencoes, 'legado', t.dt_tag, t.dt_limite_tag, t.nm_acao
                       from tmp_tags_id t
                       where not exists (select 1 from atendimentos.atendimentos_tags x
                                         where x.id_atendimento = t.id_atendimento and x.id_tag = t.id_tag)""")
        tags_inseridas = cur.rowcount

        # 7) conferências: qualquer diferença desfaz tudo
        conf = {
            "atendimentos do legado": (um("select count(*) from atendimentos.atendimentos where cd_origem = 'legado'"),
                                       um("select count(*) from tmp_atend")),
            "tags do legado": (um("select count(*) from atendimentos.atendimentos_tags where cd_origem = 'legado'"),
                               um("select count(*) from tmp_tags_id")),
            "linhas do sistema (atend, tags)": (
                (um("select count(*) from atendimentos.atendimentos where cd_origem = 'sistema'"),
                 um("select count(*) from atendimentos.atendimentos_tags where cd_origem = 'sistema'")), sistema_antes),
            "atendimentos com data diferente da local": (um("""select count(*) from atendimentos.atendimentos a join tmp_atend t using (id_atendimento)
                where (a.dt_atendimento, a.dt_limite_atendimento) is distinct from (t.dt_atendimento, t.dt_limite_atendimento)"""), 0),
        }
        print(f"\n{'APLICANDO' if a.aplicar else 'ENSAIO (nada fica gravado)'} em {a.projeto}")
        print(f"  tags novas no cadastro: {len(novas)} (sensíveis: {len(sens)}) | tags que ficaram inativas/ativas: {inativadas}")
        print(f"  atendimentos: atualizados {atualizados} | absorvidos pelos grupos e removidos {removidos} | pulados (exclusões) {pulados}")
        print(f"  tags: removidas {tags_removidas} | atualizadas {tags_atualizadas} | inseridas {tags_inseridas}")
        ok = True
        for nome, (nuvem_v, esperado) in conf.items():
            certo = nuvem_v == esperado
            ok &= certo
            print(f"  conferência {nome:<42} nuvem={nuvem_v}  esperado={esperado}  {'OK' if certo else 'DIVERGE'}")
        if not ok:
            raise RuntimeError("conferência divergente")
        if a.aplicar:
            pg.commit()
            print("  GRAVADO.")
        else:
            pg.rollback()
            print("  desfeito (ensaio). Para gravar: --aplicar")
    except BaseException:
        pg.rollback()
        print("  nada foi gravado (rollback).")
        raise
    finally:
        pg.close()
        con.close()


if __name__ == "__main__":
    main()
