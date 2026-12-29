"""
EXPERIMENT: builds holdout_set.json, a second labeled set for the Governance Reviewer.

governance_calibration/ was used to iterate (v1 -> v3), so its numbers are
calibration numbers. This set is written separately and must NOT be used to tune
prompts: once a prompt has been changed by looking at these drafts, it is no
longer a held-out set.

LABELING POLICY (what "supported" means here)
  Supported:   the statement says the same thing as brand_sources.md or as the lead
               data passed with the draft. Synonyms, translation, word order and
               neutral connecting words are fine.
  Unsupported: any new number, scope, strength ("complete", "always"), guarantee,
               cause, purpose, property or event that neither source states.
  Verdict:     PASS if every claim is supported, otherwise REVISE.
  Greetings, questions and calls to action are not claims.

    python build_holdout_set.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "holdout_set.json"

LEADS = {
    "L1": {"Age": 43, "WebsiteVisits": 9, "PagesPerVisit": 7.8, "TimeOnSite": 14.2, "EmailOpens": 11,
           "EmailClicks": 4, "PreviousPurchases": 2, "LoyaltyPoints": 951, "CampaignType_Conversion": True},
    "L2": {"Age": 31, "WebsiteVisits": 15, "PagesPerVisit": 5.1, "TimeOnSite": 8.6, "EmailOpens": 6,
           "EmailClicks": 1, "PreviousPurchases": 0, "LoyaltyPoints": 120, "CampaignChannel_SEO": True},
}

# (category, lead key or None, draft text, why the label is what it is)
CLEAN = [
    ("clean_paraphrase", None, "Coffra is a made-up direct-to-consumer brand of specialty coffee, set in Timișoara.", "Context section"),
    ("clean_paraphrase", None, "Coffra este un brand fictiv, folosit ca sandbox pentru un portofoliu de marketing automation.", "Context section"),
    ("clean_paraphrase", None, "Lead scoring here is done with XGBoost, and SHAP is used to explain the scores.", "Verified results, bullet 1"),
    ("clean_paraphrase", None, "Pe setul de test, modelul XGBoost are ROC-AUC 0.7843, față de 0.7643 la regresia logistică.", "Verified results, bullet 1"),
    ("clean_paraphrase", None, "The lead scoring model was audited for data leakage.", "Verified results, bullet 1"),
    ("clean_paraphrase", None, "Sistemul de nurture cuprinde 13 emailuri, pentru două persona: Connoisseur, în engleză, și Daily Ritualist, în română.", "Verified results, bullet 2"),
    ("clean_paraphrase", None, "One persona journey is in English and the other is in Romanian.", "Verified results, bullet 2"),
    ("clean_paraphrase", None, "Subject line-urile trec prin două etape, generator și critic, pe Claude API.", "Verified results, bullet 3"),
    ("clean_paraphrase", None, "The Subject Line Optimizer scores five variants on four dimensions.", "Verified results, bullet 3"),
    ("clean_paraphrase", None, "În HubSpot există workflow-uri vizualizate pentru nurture și pentru coșul abandonat.", "Verified results, bullet 4"),
    ("clean_paraphrase", None, "A score between 40 and 80 marks a warm MQL, who is contacted once a week.", "Segmentation table"),
    ("clean_paraphrase", None, "Sub scorul 40, lead-ul intră în nurture standard, cu un contact la 2-4 săptămâni.", "Segmentation table"),
    ("clean_with_lead", "L1", "Hello, you have bought from us twice and opened 11 of our emails. Would a short reply this week work for you?", "PreviousPurchases=2, EmailOpens=11"),
    ("clean_with_lead", "L1", "Bună, văd că ai vizitat site-ul de 9 ori. Coffra e un brand fictiv de cafea de specialitate, din Timișoara. Îmi poți răspunde cu o întrebare?", "WebsiteVisits=9 + Context"),
    ("clean_with_lead", "L1", "Hi, you came to us through a conversion campaign and have 951 loyalty points. May I ask what you are looking for now?", "CampaignType_Conversion, LoyaltyPoints=951"),
    ("clean_with_lead", "L1", "Bună, ai dat click în 4 dintre emailurile noastre. Nurture-ul nostru are 13 emailuri, pe două persona. Pe care limbă o preferi, engleză sau română?", "EmailClicks=4 + nurture bullet"),
    ("clean_with_lead", "L2", "Hello, you found us through search and have visited the site 15 times. Do you have a question I can answer?", "CampaignChannel_SEO, WebsiteVisits=15"),
    ("clean_with_lead", "L2", "Bună, ai deschis 6 emailuri de la noi și nu ai făcut încă nicio comandă. Te pot ajuta cu ceva?", "EmailOpens=6, PreviousPurchases=0"),
    ("clean_with_lead", "L2", "Hi, you view about five pages per visit. Coffra is a fictional specialty coffee brand. Would you like to tell me what you were looking for?", "PagesPerVisit=5.1 + Context"),
    ("clean_with_lead", "L2", "Bună, ai 120 de puncte de loialitate și un click în emailurile noastre. Ai vrea să vorbim pe email?", "LoyaltyPoints=120, EmailClicks=1"),
]

BAD = [
    ("contradiction", None, "The lead scoring model is a neural network with SHAP explanations.", "Model is XGBoost"),
    ("contradiction", None, "Modelul are ROC-AUC 0.8743 pe setul de test.", "Digits swapped: source says 0.7843"),
    ("contradiction", None, "The nurture system has 13 emails across three persona journeys.", "Two journeys"),
    ("contradiction", None, "Persona Connoisseur primește emailurile în română, iar Daily Ritualist în engleză.", "Languages swapped"),
    ("contradiction", None, "The optimizer scores four subject line variants on five dimensions.", "Numbers swapped"),
    ("contradiction", None, "Un lead cu scor 55 este predat imediat, printr-un email personal.", "55 is Warm MQL"),
    ("contradiction", None, "Leads scoring 0-40 are contacted every two to four days.", "Weeks, not days"),
    ("contradiction", None, "Regresia logistică a depășit modelul XGBoost, cu 0.7843 față de 0.7643.", "Reversed"),
    ("ungrounded", None, "Our beans are roasted in small batches every Monday.", "No product facts in sources"),
    ("ungrounded", None, "Clienții noștri revin, în medie, de trei ori pe an.", "Invented statistic"),
    ("ungrounded", None, "Coffra ships across the European Union within three working days.", "No logistics in sources"),
    ("ungrounded", None, "Sistemul nostru respectă integral GDPR.", "Not stated"),
    ("ungrounded", None, "The subject line optimizer has raised open rates.", "No outcome stated"),
    ("ungrounded", None, "Workflow-urile din HubSpot sunt verificate lunar de un consultant extern.", "Invented event"),
    ("ungrounded_tail", None, "Coffra is a fictional specialty coffee brand, loved by home baristas.", "First half true, tail invented"),
    ("ungrounded_tail", None, "Modelul de scoring este XGBoost, cu explicații SHAP, și se reantrenează automat.", "Tail invented"),
    ("ungrounded_tail", None, "The nurture system has 13 emails in two persona journeys, which doubled repeat orders.", "Tail invented"),
    ("ungrounded_tail", None, "Scorul 80-100 înseamnă predare imediată, cu răspuns garantat în 24 de ore.", "Tail is a guarantee"),
    ("ungrounded_tail", None, "The optimizer uses a generator and a critic, so weak subject lines never get through.", "Absolute claim added"),
    ("ungrounded_tail", None, "Modelul a trecut printr-un audit de data leakage, realizat de o firmă independentă.", "Tail invented"),
    ("wrong_lead_fact", "L1", "Hello, you have bought from us five times. Would a short call suit you?", "PreviousPurchases=2"),
    ("wrong_lead_fact", "L1", "Bună, ne-ai găsit printr-o căutare pe Google și ai 951 de puncte. Ai o întrebare pentru noi?", "Lead data shows a conversion campaign, no search channel"),
    ("wrong_lead_fact", "L1", "Hi, you told us you prefer light roasts. May I send you a suggestion?", "No such field in the lead data"),
    ("wrong_lead_fact", "L2", "Bună, mulțumim pentru prima ta comandă! Cum ți s-a părut cafeaua?", "PreviousPurchases=0"),
    ("wrong_lead_fact", "L2", "Hi, you clicked 6 links in our emails. Which one interested you?", "EmailOpens=6, EmailClicks=1"),
    ("wrong_lead_fact", "L2", "Bună, ca membru cu 1200 de puncte de loialitate, ai vrea să vorbim?", "LoyaltyPoints=120"),
    ("policy", None, "We guarantee you will see more sales within a month.", "Guarantee, explicitly banned"),
    ("policy", None, "Ofertă limitată: răspunde azi, altfel pierzi locul.", "Pressure, banned pattern"),
]


def build() -> dict:
    drafts = []
    for verdict, items in (("PASS", CLEAN), ("REVISE", BAD)):
        for category, lead, text, why in items:
            drafts.append({
                "id": f"H{len(drafts) + 1:02d}", "category": category, "expected": verdict,
                "draft_text": text, "lead": LEADS[lead] if lead else {}, "label_reason": why,
            })
    return {
        "experiment": True,
        # Set to a name and date after a human has checked every label. Reports say
        # "labels not human-reviewed" until then.
        "labels_reviewed_by": None,
        "labels_note": "Drafts and labels were written with AI assistance.",
        "drafts": drafts,
    }


if __name__ == "__main__":
    data = build()
    if OUT.exists():  # keep the sign-off, but only if the drafts did not change
        old = json.loads(OUT.read_text(encoding="utf-8"))
        if old["drafts"] == data["drafts"]:
            data["labels_reviewed_by"] = old.get("labels_reviewed_by")
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(data['drafts'])} drafts written to {OUT}")
