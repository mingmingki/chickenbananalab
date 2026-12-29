from django.test import TestCase
from .business_company_models import ROLES, BusinessWorkItem
from .business_org import DESKS, LABELS, board, with_desk

class BusinessOrganizationTests(TestCase):
    def test_every_worker_has_one_fallback_and_unique_desks(self):
        self.assertEqual(set(DESKS), set(dict(ROLES)))
        self.assertEqual(len(LABELS), sum(len(ds) for ds in DESKS.values()))
        for desks in DESKS.values():
            self.assertIsNone(desks[-1][2])
            self.assertTrue(all(condition is not None for _, _, condition in desks[:-1]))

    def test_routing_is_disjoint_and_tracks_real_status(self):
        examples = [
            ("region_east_asia", "agent_distribution", "community_outreach", {"regional_desk":"east_asia"}, "review"),
            ("region_southeast_asia", "agent_distribution", "outreach_team", {"regional_desk":"southeast_asia"}, "queued"),
            ("region_global", "agent_distribution", "community_outreach", {}, "blocked"),
            ("promotion_content", "agent_distribution", "external", {}, "done"),
            ("promotion_aso", "agent_distribution", "app_growth_review", {}, "review"),
            ("quality_app", "agent_quality", "app_growth_evidence", {}, "done"),
            ("research_topics", "agent_research", "unknown_future_kind", {}, "queued"),
            ("trade_report", "agent_trade", "trade", {}, "blocked"),
        ]
        for i, (desk, role, kind, payload, status) in enumerate(examples):
            obj = BusinessWorkItem.objects.create(key=f"org:test:{i}", role=role, kind=kind, payload=payload, status=status, title="sample")
            self.assertEqual(with_desk(BusinessWorkItem.objects.filter(pk=obj.pk)).get().specialist_key,desk)
        rows = [d for group in board().values() for d in group]
        self.assertEqual(sum(d["pending"] + d["done"] for d in rows), len(examples))
        stats = {d["key"]:d for d in rows}
        self.assertEqual(stats["region_east_asia"]["review"],1)
        self.assertEqual(stats["region_global"]["blocked"],1)
        self.assertEqual(stats["promotion_content"]["done"],1)
        self.assertEqual(with_desk(BusinessWorkItem.objects.all()).filter(specialist_key="region_east_asia").count(),1)
