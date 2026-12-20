# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tables de l'AI Arena (ADR-031, docs/04-plan-ai-arena.md) : genomes, generations, resultats,
etages, zoo de modeles, memoire de l'AI-Engine, livre de l'etage 2 (paper) et revues IA.

Separees des autres systemes : aucune ecriture dans positions, ni dans les livres d'AutoCryptoBot.
Les tables de l'etage 3 (reel, ADR-041) restent vides tant que le proprietaire n'a pas active
l'interrupteur "Live AI Arena".

Les metriques et details vivent en JSON (colonnes *_json) pour rester extensibles d'un lot a
l'autre ; seules les valeurs filtrees ou triees dans l'interface ont une colonne dediee.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow

# Codes stockes (identifiants anglais) ; libelles francais dans l'interface.
GENOME_ORIGINS = ("seed", "mutation", "crossover", "ai_engine", "witness")
# ready_for_live : etage 2, criteres de l'etage 3 remplis, en attente de la signature du
# proprietaire (lot 10.10) ; aucun ordre reel n'est envoye
GENOME_STATUSES = ("alive", "killed", "retired", "ready_for_live")
ALIVE_STATUSES = ("alive", "ready_for_live")
VERDICTS = ("promote", "mutate", "kill")  # PROMOUVOIR, MUTER, TUER
STAGES = (1, 2, 3)  # 1 historique, 2 Fake Engine de l'arene, 3 reel (bloque)


class ArenaGenome(Base):
    """Une strategie : graphe JSON a vocabulaire fixe, identifie par son hachage."""

    __tablename__ = "arena_genomes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    genome_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    genome_json: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    family: Mapped[str] = mapped_column(String(48), default="", index=True)
    origin: Mapped[str] = mapped_column(String(16), default="seed")  # GENOME_ORIGINS
    parents_json: Mapped[str] = mapped_column(Text, default="[]")  # ids des genomes parents
    models_json: Mapped[str] = mapped_column(Text, default="[]")  # cles arena_models ecoutees
    birth_generation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    hypothesis_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_witness: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="alive", index=True)
    stage: Mapped[int] = mapped_column(Integer, default=1, index=True)  # etage courant
    label: Mapped[str] = mapped_column(String(128), default="")
    # lignee (ADR-032) : hachage de l'ancetre racine en suivant le premier parent ; une graine
    # est sa propre lignee. Vide pour les genomes anterieurs, recalcule par les parents.
    lineage: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ArenaGeneration(Base):
    """Un run nocturne de l'etage 1 : fenetres, effectifs, durees des deux passes."""

    __tablename__ = "arena_generations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    # date du run (AAAA-MM-JJ, UTC) et numero de tour dans la date (ADR-033) : une generation
    # par date et par tour, relance idempotente
    run_date: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    round_no: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="running")  # running | done | failed
    seed: Mapped[int] = mapped_column(Integer, default=0)
    population: Mapped[int] = mapped_column(Integer, default=0)
    fine_pass_size: Mapped[int] = mapped_column(Integer, default=0)
    survivors: Mapped[int] = mapped_column(Integer, default=0)
    promoted: Mapped[int] = mapped_column(Integer, default=0)
    fast_pass_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    fine_pass_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    params_version: Mapped[int] = mapped_column(Integer, default=1)  # seuils du juge
    windows_json: Mapped[str] = mapped_column(Text, default="{}")  # selection, test, coffre-fort
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ArenaResult(Base):
    """Resultat d'un genome dans une generation : metriques, score, rang, verdict et motif."""

    __tablename__ = "arena_results"
    __table_args__ = (UniqueConstraint("generation_id", "genome_id", name="uq_arena_result"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    generation_id: Mapped[int] = mapped_column(Integer, index=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    sim_pass: Mapped[str] = mapped_column(String(8), default="fast")  # fast | fine
    net_return: Mapped[float | None] = mapped_column(Float, nullable=True)  # fraction, frais inclus
    max_drawdown: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_trades: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)  # VERDICTS
    eliminated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    vault_json: Mapped[str] = mapped_column(Text, default="{}")  # resultat sur le coffre-fort


class ArenaVaultUse(Base):
    """Coffre-fort consomme par une lignee (ADR-032) : une ligne par generation et par lignee
    dont au moins un agent a ete evalue sur le coffre-fort, reussi ou rate. Une lignee ne peut
    plus etre promue sur une periode qui chevauche un coffre-fort deja consomme."""

    __tablename__ = "arena_vault_uses"
    __table_args__ = (UniqueConstraint("generation_id", "lineage", name="uq_arena_vault_use"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    generation_id: Mapped[int] = mapped_column(Integer, index=True)
    lineage: Mapped[str] = mapped_column(String(64), index=True)
    vault_start_ms: Mapped[int] = mapped_column(BigInteger)
    vault_end_ms: Mapped[int] = mapped_column(BigInteger)
    n_agents: Mapped[int] = mapped_column(Integer, default=0)
    genome_ids_json: Mapped[str] = mapped_column(Text, default="[]")


class ArenaStageEvent(Base):
    """Historique des etages : promotions et retrogradations, avec motif. L'etage courant est
    recopie dans arena_genomes.stage."""

    __tablename__ = "arena_stage"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    from_stage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    to_stage: Mapped[int] = mapped_column(Integer)
    generation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")


class ArenaModel(Base):
    """Modele du zoo (pre-entraine ou entraine sur nos donnees) et son apport mesure."""

    __tablename__ = "arena_models"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(48), unique=True)  # ex. kronos-mini
    family: Mapped[str] = mapped_column(String(24))  # kronos | chronos | cryptobert | lgbm
    source: Mapped[str] = mapped_column(String(160), default="")  # depot Hugging Face, URL
    version: Mapped[str] = mapped_column(String(64), default="")
    license: Mapped[str] = mapped_column(String(32), default="")
    training_cutoff: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    training_cutoff_source: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="candidate")  # candidate|active|retired
    contribution_json: Mapped[str] = mapped_column(Text, default="{}")  # preuve d'apport
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class ArenaHypothesis(Base):
    """Memoire de l'AI-Engine : hypothese, genomes produits, resultat, lecon retenue."""

    __tablename__ = "arena_hypotheses"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    statement: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text, default="")
    generation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    genome_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(14), default="open")  # open|confirmed|refuted|...
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    lesson: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_call_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class ArenaPaperBook(Base):
    """Livre d'un agent a l'etage 2 (Fake Engine de l'arene), separe du Fake Engine."""

    __tablename__ = "arena_paper_books"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="running")  # running | closed
    initial_usd: Mapped[float] = mapped_column(Float)
    cash_usd: Mapped[float] = mapped_column(Float)
    equity_usd: Mapped[float] = mapped_column(Float)
    fees_usd: Mapped[float] = mapped_column(Float, default=0.0)
    n_trades: Mapped[int] = mapped_column(Integer, default=0)
    holdings_json: Mapped[str] = mapped_column(Text, default="{}")  # paire -> qty, cout moyen
    last_tick_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")


class ArenaPaperOrder(Base):
    """Ordre simule de l'etage 2 avec les inputs vus au moment de la decision (regle 4)."""

    __tablename__ = "arena_paper_orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(Integer, index=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    pair: Mapped[str] = mapped_column(String(24))
    side: Mapped[str] = mapped_column(String(4))  # buy | sell
    order_type: Mapped[str] = mapped_column(String(8), default="limit")  # limit | market
    post_only: Mapped[bool] = mapped_column(Boolean, default=True)
    qty: Mapped[float] = mapped_column(Float)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open|filled|cancelled|...
    filled_qty: Mapped[float] = mapped_column(Float, default=0.0)
    client_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    inputs_json: Mapped[str] = mapped_column(Text, default="{}")


class ArenaPaperFill(Base):
    """Execution simulee d'un ordre de l'etage 2, frais et slippage inclus (regle 7)."""

    __tablename__ = "arena_paper_fills"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    book_id: Mapped[int] = mapped_column(Integer, index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    pair: Mapped[str] = mapped_column(String(24))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    fee_usd: Mapped[float] = mapped_column(Float, default=0.0)
    slippage_usd: Mapped[float] = mapped_column(Float, default=0.0)
    liquidity: Mapped[str] = mapped_column(String(8), default="maker")  # maker | taker
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)


class ArenaLiveRun(Base):
    """Run reel de l'arene (etage 3, ADR-041) : cree par l'interrupteur "Live AI Arena" de
    Configuration, budget plafonne a 200 EUR. Un seul run actif (running ou paused)."""

    __tablename__ = "arena_live_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(12), default="running")  # running|paused|stopped
    budget_eur: Mapped[float] = mapped_column(Float)
    budget_usd: Mapped[float] = mapped_column(Float)
    eur_usd: Mapped[float] = mapped_column(Float)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_cycle_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    consecutive_refusals: Mapped[int] = mapped_column(Integer, default=0)
    last_breakers_json: Mapped[str] = mapped_column(Text, default="[]")


class ArenaLiveBook(Base):
    """Poche reelle d'un agent a l'etage 3 : allocation = budget / 3, cash et frais reels."""

    __tablename__ = "arena_live_books"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | closing | closed
    close_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    anchor_ms: Mapped[int] = mapped_column(BigInteger)  # debut de la periode rejouee
    allocation_usd: Mapped[float] = mapped_column(Float)
    cash_usd: Mapped[float] = mapped_column(Float)
    equity_usd: Mapped[float] = mapped_column(Float)
    fees_usd: Mapped[float] = mapped_column(Float, default=0.0)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")


class ArenaLivePosition(Base):
    """Position reelle d'un livre de l'etage 3 (ce que Revolut X a reellement execute)."""

    __tablename__ = "arena_live_positions"
    __table_args__ = (UniqueConstraint("book_id", "pair", name="uq_arena_live_position"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(Integer, index=True)
    pair: Mapped[str] = mapped_column(String(24))
    asset: Mapped[str] = mapped_column(String(16))
    qty: Mapped[float] = mapped_column(Float)
    avg_cost_usd: Mapped[float] = mapped_column(Float)
    entry_ts_ms: Mapped[int] = mapped_column(BigInteger)  # entree du rejeu suivie
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ArenaLiveOrder(Base):
    """Ordre reel de l'etage 3 avec ses inputs (regle 3), reservations et executions."""

    __tablename__ = "arena_live_orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    book_id: Mapped[int] = mapped_column(Integer, index=True)
    genome_id: Mapped[int] = mapped_column(Integer, index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    action: Mapped[str] = mapped_column(String(4))  # buy | sell
    pair: Mapped[str] = mapped_column(String(24))
    asset: Mapped[str] = mapped_column(String(16))
    qty: Mapped[float] = mapped_column(Float)
    price_usd: Mapped[float] = mapped_column(Float)
    amount_usd: Mapped[float] = mapped_column(Float)
    order_type: Mapped[str] = mapped_column(String(8), default="market")
    symbol: Mapped[str] = mapped_column(String(32), default="")
    rule: Mapped[str] = mapped_column(String(16))  # entry | exit | demotion | stop | dust
    decision_ts_ms: Mapped[int] = mapped_column(BigInteger)
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True)
    venue_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")
    closed: Mapped[bool] = mapped_column(Boolean, default=True)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)  # parti chez Revolut X
    reserved_usd: Mapped[float] = mapped_column(Float, default=0.0)
    applied_qty: Mapped[float] = mapped_column(Float, default=0.0)
    filled_price_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    fee_usd: Mapped[float] = mapped_column(Float, default=0.0)
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    inputs_json: Mapped[str] = mapped_column(Text, default="{}")


class ArenaAiReview(Base):
    """Explication, proposition ou anomalie produite par l'AI-Engine (lien vers llm_calls)."""

    __tablename__ = "arena_ai_reviews"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # explanation | proposal | anomaly
    subject_type: Mapped[str] = mapped_column(String(16), default="population")
    subject_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    llm_call_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
