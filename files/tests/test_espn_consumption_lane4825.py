#!/usr/bin/env python3
"""Synthetic tests for the ESPN consumption census, lane 4825.

Every payload here is synthetic and labelled as such. No network
call is made. Run from files with the unittest module naming this
test file.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import espn_consumption as census

NOW = "2026-12-28T06:00:00+00:00"
EVENT_ID = "sr:match:12345678"


def espn_row(**kw):
    row = {"status": "present",
           "value": {"note": "synthetic ESPN context"},
           "source": "espn", "retrieved_at": NOW,
           "role": "context", "weight": 0.0}
    row.update(kw)
    return row


def event(**kw):
    base = {"eventId": EVENT_ID, "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League",
            "restored_endpoint_context": {
                census.FAMILY: espn_row()}}
    base.update(kw)
    return base


def verdict(**kw):
    base = {"eventId": EVENT_ID, "market": "Over 1.5",
            "outcome": "Over", "probability": 0.7,
            "restored_endpoint_context": {
                census.FAMILY: espn_row()}}
    base.update(kw)
    return base


class TestEspnConsumption(unittest.TestCase):
    def test_present_without_verdict_read_is_not_consumed(self):
        # Arrival is not use: the ledger defect this slice closes.
        result = census.census_espn([event()], {})
        self.assertEqual(result["counts"]["present"], 1)
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertFalse(result["consumed_above_zero"])
        self.assertEqual(
            result["reasons"][census.REASON_PRINT_ONLY], 1)

    def test_verdict_carrying_matching_row_is_consumed(self):
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertTrue(result["consumed_above_zero"])
        self.assertEqual(result["counts"]["affected"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_ABLATION_NOT_RUN], 1)

    def test_wrong_event_verdict_is_not_joined(self):
        wrong = verdict(eventId="sr:match:87654321")
        result = census.census_espn([event()], {EVENT_ID: wrong})
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_WRONG_JOIN], 1)

    def test_null_value_counts_absent(self):
        null_event = event(restored_endpoint_context={
            census.FAMILY: espn_row(value=None)})
        result = census.census_espn(
            [null_event], {EVENT_ID: verdict()})
        self.assertEqual(result["counts"]["present"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_NULL_VALUE], 1)

    def test_simulated_fixture_refused_never_counted(self):
        sim = event(league="Simulated Reality League")
        result = census.census_espn([sim], {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["refused_simulated"], 1)
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_ablation_difference_counts_affected(self):
        ablation = verdict(probability=0.65)
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()},
            {EVENT_ID: ablation})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 1)

    def test_silent_zero_names_reason_per_fixture(self):
        missing = event(restored_endpoint_context={
            census.FAMILY: {"status": "missing", "value": None,
                            "reason": census.REASON_NO_RECORD}})
        other = event(eventId="sr:match:99999999")
        result = census.census_espn([missing, other], {})
        self.assertEqual(result["eligible"], 2)
        self.assertEqual(
            result["reasons"][census.REASON_NO_RECORD], 1)
        self.assertEqual(
            result["reasons"][census.REASON_PRINT_ONLY], 1)


class TestEspnConsumptionFixLane4840(unittest.TestCase):
    """Lane 4837 blockers, each failing first on lane 4825."""

    def test_hostile_shapes_fail_closed_never_crash(self):
        for verdicts in ("x", [verdict()], {EVENT_ID: "x"},
                         {EVENT_ID: ["x"]}):
            result = census.census_espn([event()], verdicts)
            self.assertEqual(result["counts"]["consumed"], 0)
            self.assertEqual(result["counts"]["joined"], 0)
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()}, "x")
        self.assertEqual(result["counts"]["affected"], 0)
        result = census.census_espn("x", {})
        self.assertEqual(result["eligible"], 0)

    def test_duplicate_event_counts_once(self):
        result = census.census_espn(
            [event(), event()], {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 1)
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(
            result["reasons"][census.REASON_DUPLICATE], 1)

    def test_missing_identity_never_joins(self):
        for bad_id in (None, "", 123):
            result = census.census_espn(
                [event(eventId=bad_id)], {bad_id: verdict()})
            self.assertEqual(result["eligible"], 0)
            self.assertEqual(result["counts"]["joined"], 0)
            self.assertEqual(result["counts"]["consumed"], 0)

    def test_simulated_flag_refused(self):
        sim = event(simulated=True)
        result = census.census_espn([sim], {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["refused_simulated"], 1)
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_affected_needs_same_fixture_ablation_shape(self):
        for ablation in ("x", verdict(eventId="sr:match:1",
                                       probability=0.1),
                         verdict(probability="low"),
                         verdict(market=None, probability=0.1)):
            result = census.census_espn(
                [event()], {EVENT_ID: verdict()},
                {EVENT_ID: ablation})
            self.assertEqual(result["counts"]["consumed"], 1)
            self.assertEqual(result["counts"]["affected"], 0)

    def test_reason_closed_and_source_time_shape(self):
        hostile = event(restored_endpoint_context={
            census.FAMILY: {"status": "missing", "value": None,
                            "reason": "javascript:alert(1)"}})
        result = census.census_espn([hostile], {})
        self.assertNotIn("javascript:alert(1)", result["reasons"])
        self.assertEqual(
            result["reasons"][census.REASON_NO_RECORD], 1)
        for row in (espn_row(source=123),
                    espn_row(retrieved_at=True),
                    espn_row(retrieved_at="not a time")):
            bad = verdict(restored_endpoint_context={
                census.FAMILY: row})
            result = census.census_espn(
                [event()], {EVENT_ID: bad})
            self.assertEqual(result["counts"]["consumed"], 0)

    def test_verdict_without_identity_not_joined(self):
        anon = verdict()
        del anon["eventId"]
        result = census.census_espn([event()], {EVENT_ID: anon})
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)


class TestEspnConsumptionFix2Lane4858(unittest.TestCase):
    """Lane 4853 blockers, each failing first on lane 4840."""

    def test_provenance_bound_to_event_row(self):
        invented = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(
                source="invented",
                retrieved_at="2030-01-01T00:00:00Z")})
        result = census.census_espn(
            [event()], {EVENT_ID: invented})
        self.assertEqual(result["counts"]["joined"], 1)
        self.assertEqual(result["counts"]["consumed"], 0)
        bad_event = event(restored_endpoint_context={
            census.FAMILY: espn_row(source=123,
                                    retrieved_at=False)})
        result = census.census_espn(
            [bad_event], {EVENT_ID: verdict()})
        self.assertEqual(result["counts"]["consumed"], 0)
        date_only = "2026-12-28"
        ev = event(restored_endpoint_context={
            census.FAMILY: espn_row(retrieved_at=date_only)})
        vd = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(retrieved_at=date_only)})
        result = census.census_espn([ev], {EVENT_ID: vd})
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_whitespace_identity_and_simulated_shapes(self):
        result = census.census_espn(
            [event(), event(eventId=" " + EVENT_ID + " ")],
            {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 1)
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(
            result["reasons"][census.REASON_DUPLICATE], 1)
        for flag in (1, "yes", "1", "simulated"):
            result = census.census_espn(
                [event(simulated=flag)], {EVENT_ID: verdict()})
            self.assertEqual(result["eligible"], 0, flag)
            self.assertEqual(result["refused_simulated"], 1, flag)
            self.assertEqual(result["counts"]["consumed"], 0, flag)
        for flag in (False, 0, "false", "no", None):
            result = census.census_espn(
                [event(simulated=flag)], {EVENT_ID: verdict()})
            self.assertEqual(result["counts"]["consumed"], 1, flag)

    def test_value_equality_type_strict_bounded(self):
        class EqTrue:
            def __eq__(self, other):
                return True

        class EqRaise:
            def __eq__(self, other):
                raise RuntimeError("eq boom")

        for ev_value, vd_value in ((1, True), ("", ""),
                                   ({"real": 1}, EqTrue()),
                                   (EqRaise(), EqRaise())):
            ev = event(restored_endpoint_context={
                census.FAMILY: espn_row(value=ev_value)})
            vd = verdict(restored_endpoint_context={
                census.FAMILY: espn_row(value=vd_value)})
            result = census.census_espn([ev], {EVENT_ID: vd})
            self.assertEqual(result["counts"]["consumed"], 0)
        deep = 1
        for _ in range(3000):
            deep = [deep]
        ev = event(restored_endpoint_context={
            census.FAMILY: espn_row(value=deep)})
        vd = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(value=deep)})
        result = census.census_espn([ev], {EVENT_ID: vd})
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_events_container_and_row_shape_named(self):
        for events in ({"e1": event()},
                       (item for item in [event()]), "x"):
            result = census.census_espn(
                events, {EVENT_ID: verdict()})
            self.assertEqual(result["eligible"], 0)
            self.assertEqual(result["counts"]["consumed"], 0)
            self.assertEqual(
                result["reasons"][
                    census.REASON_EVENTS_CONTAINER], 1)
        result = census.census_espn(["x", 123, None], {})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["refused_simulated"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_MALFORMED_EVENT], 3)


class TestEspnConsumptionFix3Lane4874(unittest.TestCase):
    """Lane 4870 blockers, each failing first on lane 4858."""

    def test_empty_container_value_absent(self):
        for value in ([], {}, ()):
            ev = event(restored_endpoint_context={
                census.FAMILY: espn_row(value=value)})
            vd = verdict(restored_endpoint_context={
                census.FAMILY: espn_row(value=value)})
            result = census.census_espn([ev], {EVENT_ID: vd})
            self.assertEqual(result["counts"]["present"], 0, value)
            self.assertEqual(result["counts"]["consumed"], 0, value)
        for value in (0, False, {"a": []}, [[]]):
            ev = event(restored_endpoint_context={
                census.FAMILY: espn_row(value=value)})
            vd = verdict(restored_endpoint_context={
                census.FAMILY: espn_row(value=value)})
            result = census.census_espn([ev], {EVENT_ID: vd})
            self.assertEqual(result["counts"]["consumed"], 1, value)

    def test_whitespace_mapping_keys_join(self):
        key = " " + EVENT_ID + " "
        result = census.census_espn([event()], {key: verdict()})
        self.assertEqual(result["counts"]["joined"], 1)
        self.assertEqual(result["counts"]["consumed"], 1)
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()},
            {key: verdict(probability=0.6)})
        self.assertEqual(result["counts"]["affected"], 1)

    def test_simulated_identity_never_enters_second_row(self):
        for events in ([event(simulated=True), event()],
                       [event(), event(simulated=True)],
                       [event(simulated=True),
                        event(eventId=" " + EVENT_ID + " ")]):
            result = census.census_espn(
                events, {EVENT_ID: verdict()})
            self.assertEqual(result["eligible"], 0)
            self.assertEqual(result["counts"]["consumed"], 0)
            self.assertEqual(
                result["reasons"][census.REASON_SIMULATED], 2)

    def test_verdict_ablation_containers_named(self):
        result = census.census_espn([event()], [verdict()])
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_VERDICTS_CONTAINER], 1)
        self.assertNotIn(census.REASON_PRINT_ONLY,
                         result["reasons"])
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()},
            [verdict(probability=0.6)])
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_ABLATION_CONTAINER], 1)
        self.assertNotIn(census.REASON_ABLATION_NOT_RUN,
                         result["reasons"])

    def test_ablation_pick_whitespace_not_affected(self):
        for ablation in (verdict(market=" Over 1.5 "),
                         verdict(outcome=" Over ")):
            result = census.census_espn(
                [event()], {EVENT_ID: verdict()},
                {EVENT_ID: ablation})
            self.assertEqual(result["counts"]["consumed"], 1)
            self.assertEqual(result["counts"]["affected"], 0)
        result = census.census_espn(
            [event()], {EVENT_ID: verdict(market=" Over 1.5 ")},
            {EVENT_ID: verdict()})
        self.assertEqual(result["counts"]["affected"], 0)


class TestEspnConsumptionFix4Lane4889(unittest.TestCase):
    """Lane 4883 blockers, each failing first on lane 4874."""

    def test_container_refusal_named_once_up_front(self):
        result = census.census_espn([], [verdict()])
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_VERDICTS_CONTAINER], 1)
        result = census.census_espn([], {}, [verdict()])
        self.assertEqual(
            result["reasons"][census.REASON_ABLATION_CONTAINER], 1)
        absent = event(restored_endpoint_context={
            census.FAMILY: {"status": "missing", "value": None}})
        result = census.census_espn([absent], [verdict()])
        self.assertEqual(
            result["reasons"][census.REASON_NO_RECORD], 1)
        self.assertEqual(
            result["reasons"][census.REASON_VERDICTS_CONTAINER], 1)
        print_only = verdict(restored_endpoint_context={})
        result = census.census_espn(
            [event()], {EVENT_ID: print_only},
            [verdict(probability=0.6)])
        self.assertEqual(
            result["reasons"][census.REASON_PRINT_ONLY], 1)
        self.assertEqual(
            result["reasons"][census.REASON_ABLATION_CONTAINER], 1)
        other = event(eventId="sr:match:99999999")
        result = census.census_espn([event(), other], [verdict()])
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_VERDICTS_CONTAINER], 1)
        self.assertNotIn(census.REASON_PRINT_ONLY,
                         result["reasons"])

    def test_duplicate_normalised_keys_prefer_matching_record(self):
        wrong = verdict(eventId="sr:match:99999999")
        for verdicts in ({" " + EVENT_ID: wrong,
                          EVENT_ID + " ": verdict()},
                         {EVENT_ID: wrong,
                          " " + EVENT_ID + " ": verdict()},
                         {EVENT_ID: None,
                          " " + EVENT_ID + " ": verdict()}):
            result = census.census_espn([event()], verdicts)
            self.assertEqual(result["counts"]["joined"], 1)
            self.assertEqual(result["counts"]["consumed"], 1)
            self.assertNotIn(census.REASON_WRONG_JOIN,
                             result["reasons"])
            self.assertNotIn(census.REASON_PRINT_ONLY,
                             result["reasons"])
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()},
            {" " + EVENT_ID: wrong,
             EVENT_ID + " ": verdict(probability=0.6)})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 1)
        self.assertNotIn(census.REASON_ABLATION_MALFORMED,
                         result["reasons"])
        result = census.census_espn(
            [event()], {EVENT_ID: wrong})
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_WRONG_JOIN], 1)

    def test_record_beyond_former_key_cap_joins(self):
        verdicts = {"sr:match:%08d" % i: None
                    for i in range(10001)}
        verdicts[" " + EVENT_ID + " "] = verdict()
        result = census.census_espn([event()], verdicts)
        self.assertEqual(result["counts"]["joined"], 1)
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertNotIn(census.REASON_PRINT_ONLY,
                         result["reasons"])


class TestEspnConsumptionSecurityFixLane4908(unittest.TestCase):
    """Lane 4902 blockers, each failing first on lane 4889."""

    def test_hostile_subclasses_fail_closed_never_raise(self):
        class EvilStr(str):
            def strip(self, *args):
                raise RuntimeError("strip boom")

        class EvilHashStr(str):
            def __hash__(self):
                raise RuntimeError("hash boom")

            def __eq__(self, other):
                raise RuntimeError("eq boom")

        class EvilDict(dict):
            def __bool__(self):
                raise RuntimeError("bool boom")

        class EvilList(list):
            def __iter__(self):
                raise RuntimeError("iter boom")

        class EvilFloat(float):
            def __le__(self, other):
                raise RuntimeError("le boom")

            def __ge__(self, other):
                raise RuntimeError("ge boom")

        class EvilInt(int):
            def __abs__(self):
                raise RuntimeError("abs boom")

        cases = []
        cases.append(([event(eventId=EvilStr(EVENT_ID))],
                      {EVENT_ID: verdict()}, None))
        cases.append(([event()], {EvilStr(EVENT_ID): verdict()},
                      None))
        evil_row = event(restored_endpoint_context={
            census.FAMILY: EvilDict(espn_row())})
        cases.append(([evil_row], {EVENT_ID: verdict()}, None))
        cases.append((EvilList([event()]),
                      {EVENT_ID: verdict()}, None))
        cases.append(([event()], EvilDict({EVENT_ID: verdict()}),
                      None))
        evil_source = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(source=EvilStr("espn"))})
        cases.append(([event()], {EVENT_ID: evil_source}, None))
        evil_status = event(restored_endpoint_context={
            census.FAMILY: espn_row(status=EvilHashStr("present"))})
        cases.append(([evil_status], {EVENT_ID: verdict()}, None))
        evil_value = event(restored_endpoint_context={
            census.FAMILY: espn_row(value=EvilInt(3))})
        plain_value = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(value=3)})
        cases.append(([evil_value], {EVENT_ID: plain_value}, None))
        cases.append(([event()], {EVENT_ID: verdict()},
                      {EVENT_ID: verdict(
                          market=EvilStr("Under 1.5"),
                          probability=0.6)}))
        cases.append(([event()], {EVENT_ID: verdict()},
                      {EVENT_ID: verdict(
                          probability=EvilFloat(0.6))}))
        evil_reason = event(restored_endpoint_context={
            census.FAMILY: {"status": "missing", "value": None,
                            "reason": EvilHashStr("value null")}})
        cases.append(([evil_reason], {}, None))
        for index, (events, verdicts, ablation) in \
                enumerate(cases):
            result = census.census_espn(events, verdicts, ablation)
            # Hostile ablation shapes still leave the real verdict
            # consumed, they only fail to prove affected.
            expected = 1 if index in (8, 9) else 0
            self.assertEqual(
                result["counts"]["consumed"], expected, index)
            self.assertEqual(result["counts"]["affected"], 0, index)
        result = census.census_espn(
            [event(simulated=EvilStr("false"))],
            {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["refused_simulated"], 1)
        result = census.census_espn(
            [event(league=EvilStr("Simulated League"))],
            {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["refused_simulated"], 1)
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_simulated_fields_and_srl_token_refused(self):
        for kw in ({"league": "SRL"},
                   {"league": "Foo SRL League"},
                   {"tournament_name": "Simulated Cup"},
                   {"category_name": "simulated"},
                   {"event_source": "Simulated feed"},
                   {"league": "simu\u200blated"},
                   {"league": "s\u200brl league"}):
            result = census.census_espn(
                [event(**kw)], {EVENT_ID: verdict()})
            self.assertEqual(result["eligible"], 0, kw)
            self.assertEqual(result["refused_simulated"], 1, kw)
            self.assertEqual(result["counts"]["consumed"], 0, kw)
        result = census.census_espn(
            [event(league="Srlington League",
                   tournament_name="Real Cup",
                   category_name="Senior",
                   event_source="espn")],
            {EVENT_ID: verdict()})
        self.assertEqual(result["counts"]["consumed"], 1)

    def test_simulated_claim_survives_hidden_identity_shapes(self):
        # Lane 4912: simulated evidence must claim its identity
        # even when the field budget, a text subclass identity, or
        # a dict subclass container hides it from the plain reads,
        # so the honest twin never counts consumed or affected.
        class EvilStr(str):
            def strip(self, *args):
                raise RuntimeError("strip boom")

        class EvilDict(dict):
            def get(self, *args):
                raise RuntimeError("get boom")

            def items(self):
                raise RuntimeError("items boom")

            def __bool__(self):
                raise RuntimeError("bool boom")

        ablation = {EVENT_ID: verdict(market="Under 1.5",
                                       probability=0.6)}
        over_budget = event(simulated=True)
        for i in range(1030):
            over_budget["junk%d" % i] = i
        over_budget_text = event(league="Simulated League")
        for i in range(1030):
            over_budget_text["junk%d" % i] = i
        shapes = [
            over_budget,
            over_budget_text,
            event(eventId=EvilStr(EVENT_ID), simulated=True),
            EvilDict(event(simulated=True)),
        ]
        for index, shape in enumerate(shapes):
            for events in ([shape, event()], [event(), shape]):
                result = census.census_espn(
                    events, {EVENT_ID: verdict()}, ablation)
                self.assertEqual(result["eligible"], 0, index)
                self.assertEqual(
                    result["refused_simulated"], 2, index)
                self.assertEqual(
                    result["counts"]["consumed"], 0, index)
                self.assertEqual(
                    result["counts"]["affected"], 0, index)

    def test_simulated_claim_survives_stored_key_and_padding(self):
        # Lane 4925: a subclass stored eventId key and identity
        # padding past the plain length bound must still claim
        # the identity, so the honest twin never counts.
        class EvilStr(str):
            def strip(self, *args):
                raise RuntimeError("strip boom")

            def __eq__(self, other):
                raise RuntimeError("eq boom")

            __hash__ = str.__hash__

        class LyingKey(str):
            def __eq__(self, other):
                return False

            __hash__ = str.__hash__

        ablation = {EVENT_ID: verdict(market="Under 1.5",
                                       probability=0.6)}
        stored_key = event(simulated=True)
        stored_key.pop("eventId")
        stored_key[EvilStr("eventId")] = EVENT_ID
        lying_key = event(simulated=True)
        lying_key.pop("eventId")
        lying_key[LyingKey("eventId")] = EVENT_ID
        duplicate_key = event(eventId="sr:match:87654321",
                              simulated=True)
        duplicate_key[LyingKey("eventId")] = EVENT_ID
        shapes = [
            stored_key,
            lying_key,
            duplicate_key,
            event(eventId=" " * 5000 + EVENT_ID,
                  simulated=True),
            event(eventId=EvilStr(" " * 5000 + EVENT_ID),
                  simulated=True),
            event(eventId=EVENT_ID + " " * 5000,
                  simulated=True),
        ]
        for index, shape in enumerate(shapes):
            for events in ([shape, event()], [event(), shape]):
                result = census.census_espn(
                    events, {EVENT_ID: verdict()}, ablation)
                self.assertEqual(result["eligible"], 0, index)
                self.assertEqual(
                    result["refused_simulated"], 2, index)
                self.assertEqual(
                    result["counts"]["consumed"], 0, index)
                self.assertEqual(
                    result["counts"]["affected"], 0, index)

    def test_simulated_claim_survives_past_claim_scan_bound(self):
        # Lane 4939: identity stored under a raising equality
        # subclass key after 9000 plain fields must still claim,
        # so the honest twin never counts in either order.
        # Padding past the old claim text bound claims too.
        class EvilStr(str):
            def __eq__(self, other):
                raise RuntimeError("eq boom")

            __hash__ = str.__hash__

        ablation = {EVENT_ID: verdict(market="Under 1.5",
                                       probability=0.6)}
        buried = {}
        for i in range(9000):
            buried["junk%d" % i] = i
        buried.update(event(simulated=True))
        buried.pop("eventId")
        buried[EvilStr("eventId")] = EVENT_ID
        shapes = [
            buried,
            event(eventId=" " * 200000 + EVENT_ID,
                  simulated=True),
            event(eventId=EvilStr(EVENT_ID + " " * 200000),
                  simulated=True),
        ]
        for index, shape in enumerate(shapes):
            for events in ([shape, event()], [event(), shape]):
                result = census.census_espn(
                    events, {EVENT_ID: verdict()}, ablation)
                self.assertEqual(result["eligible"], 0, index)
                self.assertEqual(
                    result["refused_simulated"], 2, index)
                self.assertEqual(
                    result["counts"]["consumed"], 0, index)
                self.assertEqual(
                    result["counts"]["affected"], 0, index)
        # Work bound: many buried rows claim in proportion to
        # input already in memory, eligible stays zero.
        rows = []
        for _ in range(20):
            row = {"junk%d" % i: i for i in range(9000)}
            row.update(event(simulated=True))
            row.pop("eventId")
            row[EvilStr("eventId")] = EVENT_ID
            rows.append(row)
        result = census.census_espn(
            rows + [event()], {EVENT_ID: verdict()}, ablation)
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)

    def test_work_budgets_refuse_by_name(self):
        big = {"sr:match:%08d" % i: None for i in range(60000)}
        result = census.census_espn([], big)
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(
            result["reasons"][
                census.REASON_VERDICTS_KEY_BUDGET], 1)
        result = census.census_espn([event()], big)
        self.assertEqual(result["counts"]["joined"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][
                census.REASON_VERDICTS_KEY_BUDGET], 1)
        self.assertNotIn(census.REASON_PRINT_ONLY,
                         result["reasons"])
        result = census.census_espn(
            [event()], {EVENT_ID: verdict()}, big)
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 0)
        self.assertEqual(
            result["reasons"][
                census.REASON_ABLATION_KEY_BUDGET], 1)
        within = {"sr:match:%08d" % i: None
                  for i in range(20000)}
        result = census.census_espn([], within)
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["reasons"], {})
        huge_record = event()
        for i in range(2000):
            huge_record["junk%d" % i] = i
        result = census.census_espn(
            [huge_record], {EVENT_ID: verdict()})
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_NO_IDENTITY], 1)

    def test_shared_reference_value_node_budget(self):
        shared = [1]
        for _ in range(6):
            shared = [shared] * 8
        ev = event(restored_endpoint_context={
            census.FAMILY: espn_row(value=shared)})
        vd = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(value=shared)})
        result = census.census_espn([ev], {EVENT_ID: vd})
        self.assertEqual(result["counts"]["present"], 0)
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(
            result["reasons"][census.REASON_NULL_VALUE], 1)
        honest = {"a": [1, 2, {"b": "x"}]}
        ev = event(restored_endpoint_context={
            census.FAMILY: espn_row(value=honest)})
        vd = verdict(restored_endpoint_context={
            census.FAMILY: espn_row(value=honest)})
        result = census.census_espn([ev], {EVENT_ID: vd})
        self.assertEqual(result["counts"]["consumed"], 1)


if __name__ == "__main__":
    unittest.main()
