"""Bilan du soir : faits du jour, texte, prompt IA, graphique et orchestration.

Module pur : aucune dépendance à Home Assistant. Le coordinateur fournit les chiffres du ledger et
les trois actions d'entrée/sortie (appel IA, envoi de la notification, écriture du graphique) ;
tout le reste — gabarit de texte, sécurisation de la réponse IA, dessin — est ici et se teste seul.

Principe de repli (LOI 1, point 5) : le texte à gabarit est toujours construit en premier. L'IA, le
graphique et l'image ne font qu'enrichir ; en cas d'erreur, de délai dépassé ou de donnée absente, le
bilan part quand même, avec ce qui a pu être produit.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Awaitable, Callable, Iterable, Sequence

_LOGGER = logging.getLogger(__name__)

AI_TIMEOUT_S = 30.0
AI_MAX_CHARS = 420
MIN_PRODUCTION_KWH = 0.05  # en deçà, on parle d'une journée sans soleil

_SERVICE_RE = re.compile(r"^[a-z0-9_]+$")


# ── Faits du jour ──────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class DailyFacts:
    day: date
    house_kwh: float = 0.0
    pv_kwh: float = 0.0
    self_consumed_kwh: float = 0.0
    import_kwh: float = 0.0
    export_kwh: float = 0.0
    net_cost_eur: float = 0.0
    autoconsumption_pct: float = 0.0
    autonomy_pct: float = 0.0
    foxcat_saving_eur: float = 0.0
    alerts: tuple[str, ...] = field(default_factory=tuple)

    def as_prompt_dict(self) -> dict[str, Any]:
        return {
            "date": self.day.isoformat(),
            "consommation_kwh": round(self.house_kwh, 1),
            "production_solaire_kwh": round(self.pv_kwh, 1),
            "autoconsommation_pct": round(self.autoconsumption_pct),
            "autonomie_pct": round(self.autonomy_pct),
            "achete_au_reseau_kwh": round(self.import_kwh, 1),
            "injecte_au_reseau_kwh": round(self.export_kwh, 1),
            "cout_net_reseau_eur": round(self.net_cost_eur, 2),
            "economie_foxcat_eur": round(self.foxcat_saving_eur, 2),
            "alertes_actives": list(self.alerts),
        }


def _num(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    return result if result == result and abs(result) != float("inf") else 0.0


def facts_from_ledger(today: dict[str, Any] | None, day: date, alerts: Iterable[str] = ()) -> DailyFacts:
    """Construit les faits à partir de ``EnergyAccounting.view()["today"]`` (clé absente = 0)."""
    t = today if isinstance(today, dict) else {}
    return DailyFacts(
        day=day,
        house_kwh=_num(t.get("house_kwh")),
        pv_kwh=_num(t.get("pv_kwh")),
        self_consumed_kwh=_num(t.get("self_consumed_kwh")),
        import_kwh=_num(t.get("import_kwh")),
        export_kwh=_num(t.get("export_kwh")),
        net_cost_eur=_num(t.get("net_grid_cost_eur")),
        autoconsumption_pct=_num(t.get("autoconsumption_pct")),
        autonomy_pct=_num(t.get("autonomy_pct")),
        foxcat_saving_eur=_num(t.get("foxcat_saving_eur")),
        alerts=tuple(str(a) for a in alerts if str(a).strip()),
    )


# ── Texte ──────────────────────────────────────────────────────────────────────────────────────
def _fr(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def _eur(value: float) -> str:
    return f"{_fr(abs(value), 2)} €"


def build_title(facts: DailyFacts) -> str:
    if facts.foxcat_saving_eur >= 0.01:
        return f"☀️ Bilan FoxCat : +{_fr(facts.foxcat_saving_eur, 2)} €"
    if facts.pv_kwh < MIN_PRODUCTION_KWH:
        return "🌥️ Bilan FoxCat du jour"
    return "⚡ Bilan FoxCat du jour"


def build_figures_line(facts: DailyFacts) -> str:
    """Ligne compacte de chiffres : toujours exacte, jamais produite par l'IA."""
    parts = [f"☀️ {_fr(facts.pv_kwh)} kWh", f"🏠 {_fr(facts.house_kwh)} kWh"]
    parts.append(f"💶 {'−' if facts.net_cost_eur < 0 else ''}{_eur(facts.net_cost_eur)}")
    if facts.foxcat_saving_eur >= 0.01:
        parts.append(f"🦊 +{_fr(facts.foxcat_saving_eur, 2)} €")
    return " · ".join(parts)


def build_template_text(facts: DailyFacts) -> str:
    """Résumé complet sans IA : variantes selon la journée (repli, et base du message)."""
    lines: list[str] = []
    if facts.pv_kwh < MIN_PRODUCTION_KWH:
        lines.append(f"Pas de production solaire aujourd'hui. Consommation de la maison : {_fr(facts.house_kwh)} kWh.")
    else:
        lines.append(f"Production solaire {_fr(facts.pv_kwh)} kWh, consommation {_fr(facts.house_kwh)} kWh.")
        lines.append(
            f"{_fr(facts.autoconsumption_pct, 0)} % de la production consommée sur place ; "
            f"le solaire a couvert {_fr(facts.autonomy_pct, 0)} % des besoins de la maison."
        )
    lines.append(f"Réseau : {_fr(facts.import_kwh)} kWh achetés, {_fr(facts.export_kwh)} kWh injectés.")
    if facts.net_cost_eur < -0.005:
        lines.append(f"Bilan financier du réseau : gain net de {_eur(facts.net_cost_eur)}.")
    else:
        lines.append(f"Coût net du réseau : {_eur(facts.net_cost_eur)}.")
    if facts.foxcat_saving_eur >= 0.01:
        lines.append(f"FoxCat vous a fait économiser {_eur(facts.foxcat_saving_eur)} aujourd'hui.")
    if facts.alerts:
        lines.append("⚠️ Alertes actives : " + " ; ".join(facts.alerts) + ".")
    return "\n".join(lines)


def build_message(facts: DailyFacts, ai_text: str | None) -> str:
    """Avec IA : chiffres exacts puis commentaire. Sans IA : texte à gabarit complet."""
    if not ai_text:
        return build_template_text(facts)
    message = build_figures_line(facts) + "\n\n" + ai_text
    if facts.alerts:
        message += "\n⚠️ " + " ; ".join(facts.alerts)
    return message


# ── IA ─────────────────────────────────────────────────────────────────────────────────────────
def build_ai_prompt(facts: DailyFacts, installation: str = "FoxCat Energy") -> str:
    data = facts.as_prompt_dict()
    rows = "\n".join(f"- {key} : {value}" for key, value in data.items())
    return (
        f"Tu es l'assistant énergie de la maison « {installation} ». Rédige en français le bilan du soir "
        "de la journée, à partir de ces seuls chiffres :\n"
        f"{rows}\n\n"
        "Consignes : 2 à 3 phrases courtes, ton chaleureux et factuel, sans markdown ni liste. "
        "N'invente aucun chiffre et n'en répète pas plus de deux. Termine par un conseil concret et "
        "prudent pour demain si les chiffres le justifient (sinon, un mot d'encouragement). "
        f"Maximum {AI_MAX_CHARS - 20} caractères."
    )


def sanitize_ai_text(raw: Any) -> str | None:
    """Réponse IA → texte sûr, ou ``None`` (alors on retombe sur le gabarit)."""
    if isinstance(raw, dict):
        raw = raw.get("data", raw.get("text", ""))
    if not isinstance(raw, str):
        return None
    text = re.sub(r"[*_`#>]+", "", raw)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 12:
        return None
    if len(text) > AI_MAX_CHARS:
        cut = text[:AI_MAX_CHARS]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = cut[: end + 1] if end >= 80 else cut.rstrip() + "…"
    return text


# ── Cible de notification ──────────────────────────────────────────────────────────────────────
def normalize_notify_service(value: Any) -> tuple[str, str] | None:
    """``notify.mobile_app_pixel`` ou ``mobile_app_pixel`` → ``("notify", "mobile_app_pixel")``."""
    if not isinstance(value, str):
        return None
    name = value.strip().lower()
    if name.startswith("notify."):
        name = name[len("notify."):]
    if not name or not _SERVICE_RE.match(name):
        return None
    return "notify", name


# ── Graphique ──────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ProfilePoint:
    """Un quart d'heure : énergies en kWh."""
    at: datetime
    pv_kwh: float
    house_kwh: float
    import_kwh: float
    export_kwh: float


_BG = (24, 29, 40)
_GRID = (58, 66, 84)
_TEXT = (225, 230, 240)
_MUTED = (150, 160, 180)
_PV = (255, 193, 7)
_HOUSE = (66, 165, 245)
_IMPORT = (239, 83, 80)


def _font(size: int):
    from PIL import ImageFont  # noqa: PLC0415 — import local : Pillow est facultatif

    for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def has_chart_data(profile: Sequence[ProfilePoint]) -> bool:
    return sum(p.pv_kwh + p.house_kwh for p in profile) > 0.01 and len(profile) >= 2


def render_chart_png(profile: Sequence[ProfilePoint], facts: DailyFacts, path: str) -> bool:
    """Dessine le profil du jour (production, consommation, achat réseau) dans un PNG.

    Bloquant : à appeler depuis un exécuteur. Renvoie ``False`` si Pillow est absent ou s'il n'y a rien
    à tracer ; ne lève jamais.
    """
    try:
        from PIL import Image, ImageDraw  # noqa: PLC0415
    except ImportError:
        _LOGGER.info("Bilan du soir : Pillow absent, graphique ignoré.")
        return False
    if not has_chart_data(profile):
        return False
    try:
        width, height = 960, 520
        left, right, top, bottom = 70, 24, 96, 56
        image = Image.new("RGB", (width, height), _BG)
        draw = ImageDraw.Draw(image)
        f_title, f_axis, f_small = _font(26), _font(16), _font(15)

        draw.text((left, 20), f"Bilan FoxCat · {facts.day.strftime('%d/%m/%Y')}", font=f_title, fill=_TEXT)
        legend_x = left
        for label, color in (
            (f"Production {_fr(facts.pv_kwh)} kWh", _PV),
            (f"Consommation {_fr(facts.house_kwh)} kWh", _HOUSE),
            (f"Achat réseau {_fr(facts.import_kwh)} kWh", _IMPORT),
        ):
            draw.rectangle((legend_x, 64, legend_x + 14, 78), fill=color)
            draw.text((legend_x + 20, 61), label, font=f_small, fill=_MUTED)
            legend_x += 20 + int(draw.textlength(label, font=f_small)) + 28

        ordered = sorted(profile, key=lambda p: p.at)
        day_start = ordered[0].at.replace(hour=0, minute=0, second=0, microsecond=0)

        def minutes(point: ProfilePoint) -> float:
            return (point.at - day_start).total_seconds() / 60.0

        span = 24 * 60.0
        kw = lambda kwh: kwh * 4.0  # quart d'heure → puissance moyenne (kW)  # noqa: E731
        peak = max([kw(p.pv_kwh) for p in ordered] + [kw(p.house_kwh) for p in ordered] + [kw(p.import_kwh) for p in ordered] + [0.5])
        step = 1.0 if peak <= 6 else 2.0 if peak <= 12 else 5.0
        ymax = step * (int(peak / step) + 1)
        plot_w, plot_h = width - left - right, height - top - bottom

        def px(minute: float) -> float:
            return left + plot_w * min(max(minute / span, 0.0), 1.0)

        def py(value_kw: float) -> float:
            return top + plot_h * (1.0 - min(max(value_kw / ymax, 0.0), 1.0))

        tick = step
        while tick <= ymax + 1e-9:
            y = py(tick)
            draw.line((left, y, width - right, y), fill=_GRID, width=1)
            draw.text((left - 8, y - 9), f"{tick:g}", font=f_axis, fill=_MUTED, anchor="ra")
            tick += step
        draw.text((left - 8, top - 28), "kW", font=f_axis, fill=_MUTED, anchor="ra")
        for hour in range(0, 25, 3):
            x = px(hour * 60.0)
            draw.line((x, top, x, top + plot_h), fill=_GRID, width=1)
            draw.text((x, top + plot_h + 10), f"{hour:02d}h", font=f_axis, fill=_MUTED, anchor="ma")
        draw.line((left, top + plot_h, width - right, top + plot_h), fill=_MUTED, width=2)

        def series(getter) -> list[tuple[float, float]]:
            return [(px(minutes(p) + 7.5), py(kw(getter(p)))) for p in ordered]

        pv_points = series(lambda p: p.pv_kwh)
        base = top + plot_h
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        odraw.polygon([(pv_points[0][0], base), *pv_points, (pv_points[-1][0], base)], fill=(*_PV, 90))
        image.paste(overlay, (0, 0), overlay)
        draw = ImageDraw.Draw(image)
        draw.line(pv_points, fill=_PV, width=3, joint="curve")
        draw.line(series(lambda p: p.import_kwh), fill=_IMPORT, width=2, joint="curve")
        draw.line(series(lambda p: p.house_kwh), fill=_HOUSE, width=3, joint="curve")

        image.save(path, format="PNG", optimize=True)
        return True
    except Exception as err:  # noqa: BLE001 — un dessin raté ne doit jamais bloquer le bilan
        _LOGGER.warning("Bilan du soir : graphique non généré (%s)", err)
        return False


def write_chart_file(directory: str, name: str, profile: Sequence[ProfilePoint], facts: DailyFacts, keep: int = 3) -> bool:
    """Écrit ``directory/name`` puis ne garde que les ``keep`` derniers ``bilan_*.png``. Bloquant, ne lève jamais."""
    import os  # noqa: PLC0415

    try:
        os.makedirs(directory, exist_ok=True)
        if not render_chart_png(profile, facts, os.path.join(directory, name)):
            return False
        old = sorted(f for f in os.listdir(directory) if f.startswith("bilan_") and f.endswith(".png"))
        for stale in old[:-max(keep, 1)]:
            os.remove(os.path.join(directory, stale))
        return True
    except OSError as err:
        _LOGGER.warning("Bilan du soir : écriture du graphique impossible (%s)", err)
        return False


# ── Orchestration ──────────────────────────────────────────────────────────────────────────────
@dataclass
class ReportResult:
    sent: bool = False
    source: str = "gabarit"  # « gabarit » ou « ia »
    chart: bool = False
    title: str = ""
    message: str = ""
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "sent": self.sent, "source": self.source, "chart": self.chart,
            "title": self.title, "message": self.message, "error": self.error,
        }


AiCall = Callable[[str], Awaitable[Any]]
ChartWriter = Callable[[Sequence[ProfilePoint], DailyFacts], Awaitable["str | None"]]
NotifyCall = Callable[[str, str, "str | None"], Awaitable[None]]


async def run_report(
    facts: DailyFacts,
    profile: Sequence[ProfilePoint],
    *,
    notify: NotifyCall,
    ai_call: AiCall | None = None,
    chart_writer: ChartWriter | None = None,
    installation: str = "FoxCat Energy",
    ai_timeout_s: float = AI_TIMEOUT_S,
) -> ReportResult:
    """Construit puis envoie le bilan. N'élève jamais : l'échec d'une étape optionnelle est absorbé."""
    result = ReportResult(title=build_title(facts))

    ai_text: str | None = None
    if ai_call is not None:
        try:
            ai_text = sanitize_ai_text(await asyncio.wait_for(ai_call(build_ai_prompt(facts, installation)), ai_timeout_s))
        except Exception as err:  # noqa: BLE001 — repli sur le gabarit
            _LOGGER.warning("Bilan du soir : IA indisponible, texte à gabarit utilisé (%s)", err)
            ai_text = None
    result.source = "ia" if ai_text else "gabarit"
    result.message = build_message(facts, ai_text)

    image_url: str | None = None
    if chart_writer is not None:
        try:
            image_url = await chart_writer(profile, facts)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Bilan du soir : graphique indisponible (%s)", err)
            image_url = None
    result.chart = bool(image_url)

    try:
        await notify(result.title, result.message, image_url)
        result.sent = True
    except Exception as err:  # noqa: BLE001
        result.error = f"Envoi impossible : {err}"
        _LOGGER.warning("Bilan du soir : %s", result.error)
    return result
