# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Registre des parametres editables depuis l'UI (page Configuration)."""

from __future__ import annotations

from dataclasses import dataclass, field

LIVE_CONFIRM_PHRASE = "JE PASSE EN LIVE"

# Categories de notifications Discord (ADR-024)
NOTIFY_CATEGORIES: tuple[str, ...] = (
    "alertes",
    "ordres",
    "recommandations",
    "opportunites",
    "resume",
    "satellite",
    "ops",
    "autobot",
    "arena",
)


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    group: str
    kind: str  # secret | text | number | bool | select | multiselect
    description: str
    options: tuple[str, ...] = ()
    restart_required: bool = False
    multiline: bool = False


@dataclass(frozen=True)
class GroupSpec:
    id: str
    label: str
    description: str
    test_target: str | None = None
    fields: tuple[FieldSpec, ...] = field(default_factory=tuple)


GROUPS: tuple[GroupSpec, ...] = (
    GroupSpec(
        "capital",
        "Capital de reference",
        "Capital du run paper et repartition core / satellite.",
        fields=(
            FieldSpec(
                "initial_capital_usd",
                "Capital initial (USD)",
                "capital",
                "number",
                "Capital total simule. 90 % core, le reste satellite.",
            ),
            FieldSpec(
                "satellite_max_pct",
                "Part satellite maximale",
                "capital",
                "number",
                "Fraction du capital total allouee a la poche satellite (0.10 = 10 %).",
            ),
        ),
    ),
    GroupSpec(
        "llm",
        "Fournisseur LLM",
        "Modele utilise par les agents (scoring, explication, veille, post-mortem). Jamais dans "
        "la boucle de decision.",
        test_target="llm",
        fields=(
            FieldSpec(
                "llm_provider",
                "Fournisseur",
                "llm",
                "select",
                "anthropic ou openai.",
                options=("anthropic", "openai"),
            ),
            FieldSpec(
                "anthropic_api_key",
                "Cle API Anthropic",
                "llm",
                "secret",
                "console.anthropic.com > API keys.",
            ),
            FieldSpec(
                "llm_model",
                "Modele Anthropic",
                "llm",
                "text",
                "Ex. claude-sonnet-5, claude-haiku-4-5-20251001.",
            ),
            FieldSpec(
                "openai_api_key",
                "Cle API OpenAI",
                "llm",
                "secret",
                "platform.openai.com > API keys.",
            ),
            FieldSpec("openai_model", "Modele OpenAI", "llm", "text", "Ex. gpt-4o-mini, gpt-4.1."),
            FieldSpec(
                "llm_daily_budget_usd",
                "Budget quotidien (USD)",
                "llm",
                "number",
                "Au-dela, les appels sont differes jusqu'au lendemain.",
            ),
        ),
    ),
    GroupSpec(
        "exchange",
        "Exchange",
        "Cles trade only, retrait desactive, IP whitelist. Inutiles en paper (donnees publiques).",
        test_target="exchange",
        fields=(
            FieldSpec(
                "exchange",
                "Exchange",
                "exchange",
                "select",
                "bybit recommande (2 ans d'historique de funding public).",
                options=("bybit", "okx"),
                restart_required=True,
            ),
            FieldSpec(
                "exchange_api_key",
                "Cle API",
                "exchange",
                "secret",
                "Droits : spot + derives, sans retrait.",
            ),
            FieldSpec("exchange_api_secret", "Secret API", "exchange", "secret", ""),
            FieldSpec(
                "exchange_api_passphrase",
                "Passphrase (OKX)",
                "exchange",
                "secret",
                "Uniquement pour OKX.",
            ),
        ),
    ),
    GroupSpec(
        "revolutx",
        "Revolut X (conseiller)",
        "Compte reel en lecture seule : la plateforme lit soldes, ordres et marche pour "
        "conseiller, elle ne passe jamais d'ordre. Cle API creee dans Revolut X > Profil > "
        "API Keys a partir d'une cle publique Ed25519.",
        test_target="revolutx",
        fields=(
            FieldSpec(
                "revolutx_api_key",
                "Cle API",
                "revolutx",
                "secret",
                "Cle de 64 caracteres affichee par Revolut X apres l'ajout de la cle publique.",
            ),
            FieldSpec(
                "revolutx_private_key",
                "Cle privee Ed25519 (PEM)",
                "revolutx",
                "secret",
                "Contenu de private.pem (openssl genpkey -algorithm ed25519), lignes BEGIN et END "
                "comprises. Ne quitte jamais le serveur.",
                multiline=True,
            ),
            FieldSpec(
                "revolutx_api_url",
                "URL de l'API",
                "revolutx",
                "text",
                "https://revx.revolut.com/api/1.0 par defaut.",
            ),
            FieldSpec(
                "revolutx_execution_enabled",
                "Autoriser le bouton Executer",
                "revolutx",
                "bool",
                "Ordres reels depuis la page Revolut X (compte reel, hors mode paper / live de la "
                "plateforme). Desactive par defaut.",
            ),
            FieldSpec(
                "revolutx_max_order_usd",
                "Plafond par ordre (USD)",
                "revolutx",
                "number",
                "Au-dela, l'ordre est refuse.",
            ),
            FieldSpec(
                "revolutx_daily_max_usd",
                "Plafond par jour (USD)",
                "revolutx",
                "number",
                "Cumul des ordres envoyes depuis minuit UTC.",
            ),
        ),
    ),
    GroupSpec(
        "hummingbot",
        "Hummingbot (core en live)",
        "hummingbot-api : execution du funding arb en live.",
        test_target="hummingbot",
        fields=(
            FieldSpec(
                "hummingbot_api_url",
                "URL de l'API",
                "hummingbot",
                "text",
                "http://hummingbot-api:8000 en Docker, http://localhost:8001 en local.",
            ),
            FieldSpec("hummingbot_api_user", "Utilisateur", "hummingbot", "text", ""),
            FieldSpec("hummingbot_api_password", "Mot de passe", "hummingbot", "secret", ""),
            FieldSpec("hummingbot_bot_name", "Nom du bot", "hummingbot", "text", ""),
        ),
    ),
    GroupSpec(
        "freqtrade",
        "Freqtrade (labo dry-run)",
        "API REST du conteneur Freqtrade, lecture seule.",
        test_target="freqtrade",
        fields=(
            FieldSpec(
                "freqtrade_api_url",
                "URL de l'API",
                "freqtrade",
                "text",
                "http://freqtrade:8080 en Docker, http://localhost:8081 en local.",
            ),
            FieldSpec("freqtrade_api_user", "Utilisateur", "freqtrade", "text", ""),
            FieldSpec("freqtrade_api_password", "Mot de passe", "freqtrade", "secret", ""),
        ),
    ),
    GroupSpec(
        "sources",
        "Sources satellite",
        "DexScreener et GoPlus sont publics. Cles optionnelles pour elargir le sourcing.",
        fields=(
            FieldSpec(
                "coingecko_api_key",
                "Cle CoinGecko (demo)",
                "sources",
                "secret",
                "Active la source recently added.",
            ),
            FieldSpec(
                "cryptopanic_api_key",
                "Cle CryptoPanic",
                "sources",
                "secret",
                "Active les news CryptoPanic.",
            ),
            FieldSpec(
                "news_extra_keywords",
                "Mots-cles de news ajoutes",
                "sources",
                "text",
                "Facultatif, separes par des virgules. S'ajoutent aux termes des "
                "recommandations et des opportunites (page News).",
            ),
            FieldSpec(
                "news_digest_time",
                "Heure du resume IA du matin",
                "sources",
                "text",
                "Format HH:MM, heure de Paris (defaut 07:00). Envoye sur Discord "
                "(categorie Resumes).",
            ),
        ),
    ),
    GroupSpec(
        "notifications",
        "Notifications Discord",
        "Messages envoyes dans un salon Discord par webhook (ADR-024). Envoi seul : rien ne "
        "pilote le trading depuis Discord.",
        test_target="discord",
        fields=(
            FieldSpec(
                "discord_enabled",
                "Activer Discord",
                "notifications",
                "bool",
                "Interrupteur general des notifications.",
            ),
            FieldSpec(
                "discord_webhook_url",
                "URL du webhook",
                "notifications",
                "secret",
                "Parametres du salon > Integrations > Webhooks > Copier l'URL. Secret : quiconque "
                "la connait peut ecrire dans le salon.",
            ),
            FieldSpec(
                "discord_mention_user_id",
                "Id utilisateur a mentionner",
                "notifications",
                "text",
                "Mode developpeur Discord > clic droit sur votre profil > Copier l'identifiant.",
            ),
            FieldSpec(
                "notify_min_severity",
                "Severite minimale",
                "notifications",
                "select",
                "info recoit tout (resumes, recommandations) ; warning et critical filtrent.",
                options=("info", "warning", "critical"),
            ),
            FieldSpec(
                "notify_categories",
                "Categories envoyees",
                "notifications",
                "multiselect",
                "Types de messages envoyes dans le salon.",
                options=NOTIFY_CATEGORIES,
            ),
            FieldSpec(
                "notify_mention_categories",
                "Categories avec mention",
                "notifications",
                "multiselect",
                "Ces messages vous mentionnent (notification push Discord).",
                options=NOTIFY_CATEGORIES,
            ),
            FieldSpec(
                "daily_summary_time",
                "Heure du resume quotidien",
                "notifications",
                "text",
                "Format HH:MM, heure de Paris (defaut 20:00).",
            ),
            FieldSpec(
                "public_base_url",
                "Adresse de l'interface",
                "notifications",
                "text",
                "Base des liens dans les messages (defaut http://localhost:5174).",
            ),
        ),
    ),
    GroupSpec(
        "wallets",
        "Wallets satellite (V2, inutilises en paper)",
        "Wallets dedies et plafonnes pour l'execution DEX. Cles stockees chiffrees sur le serveur "
        "d'execution uniquement.",
        fields=(
            FieldSpec("satellite_wallet_solana_address", "Adresse Solana", "wallets", "text", ""),
            FieldSpec(
                "satellite_wallet_solana_private_key",
                "Cle privee Solana",
                "wallets",
                "secret",
                "Keypair dedie, alimente en SOL (gas) et USDC (poche).",
            ),
            FieldSpec("satellite_wallet_evm_address", "Adresse EVM (Base)", "wallets", "text", ""),
            FieldSpec(
                "satellite_wallet_evm_private_key",
                "Cle privee EVM",
                "wallets",
                "secret",
                "Wallet dedie, alimente en ETH sur Base (gas) et USDC.",
            ),
        ),
    ),
)

FIELDS: dict[str, FieldSpec] = {f.key: f for g in GROUPS for f in g.fields}
