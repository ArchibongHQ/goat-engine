"""Arbiter research presence audit, holistic edit one.

Peter approved the holistic plan as edited at 12:51 West Africa
Time on 21 December 2026. The Arbiter detects whether research
papers and research recommendations from external research are
present in the analysis and passes all issues found, with sources
and references, to fixing agents.

The registry below is drawn from the repository research records:
the combined reports DeepSeek coverage record and the P3 research
queue register. Each entry names the recommendation, its source,
its reference, and the evidence keys an analysis record must carry
for the recommendation to count as present. Presence is read from
evidence keys on the analysis record only. A missing
recommendation becomes an Arbiter issue with source and reference
named. Nothing is ever invented as present, and an analysis record
carrying no evidence keys reads unknown, never present.
"""
from arbiter_issues import make_issue

REGISTRY = (
    {
        "id": "deepseek-rec-1-incremental-information",
        "recommendation": "Test whether engine chance carries "
                          "information the margin free closing price "
                          "has not priced, fitted as a logarithmic "
                          "opinion pool weight.",
        "source": "DeepSeek engine and story selector independent "
                  "audit, 14 December 2026",
        "reference": "docs/combined-reports-deepseek-coverage-"
                     "2026-12-20.md, recommendation one",
        "evidence_keys": ("log_opinion_pool_weight",),
    },
    {
        "id": "deepseek-rec-2-combined-score-weighting",
        "recommendation": "Use equal or shrunk combined score "
                          "weights, documented provisional, with a "
                          "registered sample threshold before learned "
                          "weights replace them.",
        "source": "DeepSeek engine and story selector independent "
                  "audit, 14 December 2026",
        "reference": "docs/combined-reports-deepseek-coverage-"
                     "2026-12-20.md, recommendation two",
        "evidence_keys": ("combined_score_weights",),
    },
    {
        "id": "p3-1-conditional-dependence-scoreline",
        "recommendation": "Fit a conditional dependence scoreline "
                          "beyond the Dixon Coles correlation prior "
                          "and judge it against the incumbent and "
                          "the market.",
        "source": "P3 research queue evidence gate register, "
                  "14 December 2026",
        "reference": "docs/p3-research-queue-register.md, item P3-1",
        "evidence_keys": ("conditional_dependence_scoreline",),
    },
    {
        "id": "p3-2-venn-abers-intervals",
        "recommendation": "Print Venn Abers probability intervals on "
                          "claimed confidence once bins settle.",
        "source": "P3 research queue evidence gate register, "
                  "14 December 2026",
        "reference": "docs/p3-research-queue-register.md, item P3-2",
        "evidence_keys": ("venn_abers_interval",),
    },
    {
        "id": "calibration-brier-log-loss",
        "recommendation": "Score hit rate against claimed confidence "
                          "with Brier score and log loss on settled "
                          "picks before any calibration claim.",
        "source": "Combined reports calibration plan, "
                  "20 December 2026",
        "reference": "docs/combined-reports-deepseek-coverage-"
                     "2026-12-20.md, calibration plan",
        "evidence_keys": ("brier_score", "log_loss"),
    },
)


def validate_registry(registry):
    """Refuse a registry entry without source or reference."""
    seen = set()
    for entry in registry:
        for field in ("id", "recommendation", "source", "reference"):
            if not entry.get(field):
                raise ValueError(
                    "registry entry needs %s" % field)
        if not entry.get("evidence_keys"):
            raise ValueError(
                "registry entry %s needs evidence keys" % entry["id"])
        if entry["id"] in seen:
            raise ValueError("duplicate registry id %s" % entry["id"])
        seen.add(entry["id"])
    return True


def audit_research_presence(analysis, registry=REGISTRY,
                            maker=None, checker=None):
    """Audit one analysis record against the research registry.

    Returns one row per recommendation naming presence, absence, or
    unknown, plus Arbiter issues for every absent or unknown entry,
    each issue carrying source, reference, evidence identifiers,
    severity, and maker and checker separated handoff.
    """
    validate_registry(registry)
    if not analysis or not analysis.get("fixture_id"):
        raise ValueError("analysis record needs a fixture identity")
    evidence_ids = [str(item) for item in
                    (analysis.get("evidence_ids") or [])]
    if not evidence_ids:
        raise ValueError("analysis record needs evidence identifiers")
    keys = analysis.get("evidence_keys")
    rows = []
    issues = []
    for entry in registry:
        if keys is None:
            presence = "unknown"
        elif all(key in keys for key in entry["evidence_keys"]):
            presence = "present"
        else:
            presence = "absent"
        rows.append({
            "recommendation_id": entry["id"],
            "recommendation": entry["recommendation"],
            "source": entry["source"],
            "reference": entry["reference"],
            "presence": presence,
            "evidence_ids": list(evidence_ids),
        })
        if presence != "present":
            issues.append(make_issue(
                engine="arbiter",
                kind="analysis_error",
                taxonomy_class="missing_or_stale_data",
                fixture_id=analysis["fixture_id"],
                market={"market": "research_presence",
                        "specifier": entry["id"],
                        "outcome": presence},
                evidence_ids=evidence_ids,
                severity="degraded_quality",
                changed_choice=False,
                detail=(
                    "Research recommendation %s is %s in the "
                    "analysis. Source: %s. Reference: %s. "
                    "Recommendation: %s"
                    % (entry["id"], presence, entry["source"],
                       entry["reference"], entry["recommendation"])),
                maker=maker, checker=checker,
                board_date=analysis.get("board_date")))
    summary = {
        "present": sum(1 for row in rows
                       if row["presence"] == "present"),
        "absent": sum(1 for row in rows
                      if row["presence"] == "absent"),
        "unknown": sum(1 for row in rows
                       if row["presence"] == "unknown"),
    }
    return {"rows": rows, "issues": issues, "summary": summary}
