from datetime import timedelta

from sqlmodel import Session, col, select

from app import clock
from app.database import engine
from app.models import Alert, Hub, Ping, Truck
from app.models.enums import AlertStatus, DelayReason, TruckStatus
from app.services import fleet
from app.services.rules import is_held_at_hub
from tests.helpers import (
    DELAYED,
    FIVE,
    HELD,
    KA01,
    KA22,
    KA25,
    MH,
    OFFLINE,
    READY,
    STOPPED,
    advance,
    alert_ids,
    get_alert,
    levels,
    refresh_pings,
    run_rules,
    unresolved,
    update,
)

HUB_SIDE = FIVE[:4]


# ---- detection after seed -------------------------------------------------


def test_seed_raises_exactly_the_planted_alerts():
    with Session(engine) as s:
        found: dict[str, set] = {}
        for truck_no, alert_type in unresolved(s):
            found.setdefault(truck_no, set()).add(alert_type)
        assert found == {MH: {HELD}, KA25: {HELD, DELAYED}, KA01: {STOPPED}, KA22: {READY}}
        assert len(s.exec(select(Alert)).all()) == 5  # no other truck, no gps_offline


def test_alerts_start_open_at_the_right_level_with_the_right_hub():
    with Session(engine) as s:
        found = unresolved(s)
        hubs = {h.id: h.name for h in s.exec(select(Hub))}
        assert [hubs.get(found[k].hub_id) for k in FIVE] == [
            "Pune",
            "Hubballi",
            "Hubballi",
            "Bengaluru",
            None,
        ]
        assert [found[k].escalation_level for k in FIVE] == [0, 0, 0, 0, 1]
        assert all(a.status == AlertStatus.OPEN for a in found.values())
        assert all(clock.now() - a.created_at < timedelta(minutes=1) for a in found.values())


def test_is_idle_in_the_api_matches_the_held_rule():
    with Session(engine) as s:
        now = clock.now()
        views = fleet.list_trucks(s, now)
        trucks = s.exec(select(Truck).order_by(Truck.truck_no)).all()
        assert all(v.is_idle == is_held_at_hub(t, now) for v, t in zip(views, trucks, strict=True))


def test_second_evaluate_changes_nothing():
    with Session(engine) as s:
        before = {k: a.id for k, a in unresolved(s).items()}
    result = run_rules()
    with Session(engine) as s:
        after = {k: a.id for k, a in unresolved(s).items()}
        total = len(s.exec(select(Alert)).all())
    assert (result.created, result.resolved, result.escalated) == (0, 0, 0)
    assert before == after
    assert total == 5


# ---- escalation by age ----------------------------------------------------


def test_escalation_by_age_reaches_director_at_four_hours():
    ids = alert_ids()
    advance(hours=1, minutes=59)
    refresh_pings()
    run_rules()
    assert levels(ids) == [0, 0, 0, 0, 1]  # road alert already at the fleet manager
    advance(minutes=2)
    refresh_pings()
    run_rules()
    assert levels(ids) == [1, 1, 1, 1, 1]
    advance(hours=2)
    refresh_pings()
    run_rules()
    assert levels(ids) == [2, 2, 2, 2, 2]  # road alert too


def test_escalating_keeps_one_open_alert_per_truck_and_type():
    ids = alert_ids()
    advance(hours=4, minutes=1)
    refresh_pings()
    run_rules()
    with Session(engine) as s:
        for (truck_no, alert_type), alert_id in ids.items():
            rows = s.exec(
                select(Alert).where(Alert.truck_no == truck_no, Alert.type == alert_type)
            ).all()
            assert [(r.id, r.status) for r in rows] == [(alert_id, AlertStatus.OPEN)]


# ---- no-reply rule --------------------------------------------------------


def test_no_reply_rule_variants():
    ids = alert_ids()
    now = clock.now()
    for alert_id in ids.values():
        update(Alert, alert_id, last_notified_at=now)
    update(
        Alert,
        ids[(KA25, HELD)],
        acknowledged_at=now,
        status=AlertStatus.ACKNOWLEDGED,
    )
    update(Alert, ids[(KA25, DELAYED)], reason=DelayReason.DOCKS_FULL)

    advance(minutes=29)
    refresh_pings()
    run_rules()
    assert levels(ids) == [0, 0, 0, 0, 1]  # nothing before 30 minutes

    advance(minutes=2)
    refresh_pings()
    run_rules()
    no_reply_a, acked, with_reason, no_reply_b, road = (get_alert(i) for i in ids.values())
    assert (no_reply_a.escalation_level, no_reply_a.reason) == (1, DelayReason.NO_REPLY)
    assert (no_reply_b.escalation_level, no_reply_b.reason) == (1, DelayReason.NO_REPLY)
    assert (acked.escalation_level, acked.reason) == (0, None)
    assert acked.status == AlertStatus.ACKNOWLEDGED
    assert (with_reason.escalation_level, with_reason.reason) == (0, DelayReason.DOCKS_FULL)
    assert (road.escalation_level, road.reason) == (1, None)  # level-1 alerts are skipped


def test_managers_later_answer_replaces_no_reply():
    ids = alert_ids()
    update(Alert, ids[(MH, HELD)], last_notified_at=clock.now())
    advance(minutes=31)
    refresh_pings()
    run_rules()
    assert get_alert(ids[(MH, HELD)]).reason == DelayReason.NO_REPLY
    update(Alert, ids[(MH, HELD)], reason=DelayReason.WAITING_LOAD)
    run_rules()
    assert get_alert(ids[(MH, HELD)]).reason == DelayReason.WAITING_LOAD


# ---- resolving ------------------------------------------------------------


def test_alerts_resolve_when_their_conditions_clear():
    ids = alert_ids()
    update(Truck, KA01, status=TruckStatus.IN_TRANSIT)
    update(Truck, MH, status=TruckStatus.IN_TRANSIT, current_hub_id=None)
    update(Truck, KA22, status=TruckStatus.AT_HUB)
    update(Truck, KA25, planned_departure=None)
    result = run_rules()
    assert result.resolved == 4
    for key in (*HUB_SIDE[:1], (KA25, DELAYED), (KA22, READY), (KA01, STOPPED)):
        alert = get_alert(ids[key])
        assert alert.status == AlertStatus.RESOLVED
        assert alert.resolved_at is not None
    assert get_alert(ids[(KA25, HELD)]).status == AlertStatus.OPEN  # still held
    with Session(engine) as s:
        assert len(unresolved(s)) == 1


def test_a_returning_condition_makes_a_new_alert_and_leaves_the_old_one_resolved():
    old_id = alert_ids()[(KA01, STOPPED)]
    update(Truck, KA01, status=TruckStatus.IN_TRANSIT)
    run_rules()
    update(Truck, KA01, status=TruckStatus.STOPPED)
    run_rules()
    with Session(engine) as s:
        rows = s.exec(select(Alert).where(Alert.truck_no == KA01, Alert.type == STOPPED)).all()
    assert len(rows) == 2
    assert {r.id: r.status for r in rows}[old_id] == AlertStatus.RESOLVED
    assert sorted(r.status.value for r in rows) == ["open", "resolved"]


def test_an_acknowledged_alert_resolves_when_its_condition_clears():
    held_id = alert_ids()[(KA25, HELD)]
    update(Alert, held_id, status=AlertStatus.ACKNOWLEDGED, acknowledged_at=clock.now())
    run_rules()
    assert get_alert(held_id).status == AlertStatus.ACKNOWLEDGED  # still held, no duplicate
    update(Truck, KA25, arrived_at_hub=clock.now())
    run_rules()
    assert get_alert(held_id).status == AlertStatus.RESOLVED


def test_a_ping_without_speed_breaks_the_stopped_run():
    stopped_id = alert_ids()[(KA01, STOPPED)]
    with Session(engine) as s:
        s.add(Ping(truck_no=KA01, latitude=14.2, longitude=76.4, ts=clock.now(), speed_kmph=None))
        s.commit()
    run_rules()
    assert get_alert(stopped_id).status == AlertStatus.RESOLVED


def test_less_than_an_hour_of_speed_zero_is_not_stopped_on_route():
    stopped_id = alert_ids()[(KA01, STOPPED)]
    with Session(engine) as s:
        for ping in s.exec(select(Ping).where(Ping.truck_no == KA01)):
            if ping.ts < clock.now() - timedelta(minutes=40):
                s.delete(ping)
        s.commit()
    run_rules()
    assert get_alert(stopped_id).status == AlertStatus.RESOLVED


# ---- gps offline ----------------------------------------------------------


def test_gps_offline_is_raised_at_level_one_and_resolves_with_a_fresh_ping():
    with Session(engine) as s:
        moving = s.exec(select(Truck).where(Truck.status == TruckStatus.IN_TRANSIT)).first()
        parked = s.exec(
            select(Truck).where(Truck.status == TruckStatus.AT_HUB, col(Truck.is_loaded).is_(False))
        ).first()
        moving_no, parked_no, parked_hub = moving.truck_no, parked.truck_no, parked.current_hub_id
    stale = clock.now() - timedelta(minutes=31)
    update(Truck, moving_no, last_ping_at=stale)
    update(Truck, parked_no, last_ping_at=stale)
    run_rules()
    with Session(engine) as s:
        found = unresolved(s)
    assert found[(moving_no, OFFLINE)].escalation_level == 1
    assert found[(moving_no, OFFLINE)].hub_id is None
    assert found[(parked_no, OFFLINE)].hub_id == parked_hub  # carries the hub when at one
    update(Truck, moving_no, last_ping_at=clock.now())
    update(Truck, parked_no, last_ping_at=clock.now())
    run_rules()
    with Session(engine) as s:
        found = unresolved(s)
    assert (moving_no, OFFLINE) not in found
    assert (parked_no, OFFLINE) not in found


# ---- what the API shows ---------------------------------------------------


def _alert_rows(client) -> dict:
    return {(a["truck_no"], a["type"]): a for a in client.get("/alerts").json()}


def test_api_shows_the_right_owner_for_each_alert_type(client):
    rows = _alert_rows(client)
    summary = {
        k: (a["owner_role"], a["escalation_level"], a["is_escalated"]) for k, a in rows.items()
    }
    assert summary == {
        (MH, "held_at_hub"): ("hub_manager", 0, False),
        (KA25, "held_at_hub"): ("hub_manager", 0, False),
        (KA25, "departure_delayed"): ("hub_manager", 0, False),
        (KA22, "ready_not_dispatched"): ("hub_manager", 0, False),
        (KA01, "stopped_on_route"): ("fleet_manager", 1, False),
    }
    assert rows[(KA01, "stopped_on_route")]["hub_name"] is None
    assert rows[(MH, "held_at_hub")]["hub_name"] == "Pune"
    ids = [a["id"] for a in client.get("/alerts").json()]
    assert ids == sorted(ids, reverse=True)  # newest first


def test_api_kpis_at_seed_time(client):
    kpis = client.get("/kpis").json()
    assert (kpis["open_alerts"], kpis["acknowledged_alerts"], kpis["escalated_alerts"]) == (5, 0, 0)
    assert (kpis["idle_trucks"], kpis["reason_pending"]) == (2, 2)
    trucks = {t["truck_no"]: t for t in client.get("/trucks").json()}
    assert trucks[KA01]["owner_role"] == "fleet_manager"
    assert trucks[MH]["owner_role"] == "hub_manager"
    assert [a["type"] for a in client.get(f"/trucks/{KA01}").json()["alerts"]] == [
        "stopped_on_route"
    ]


def test_api_after_escalation_shows_fleet_manager_then_director(client):
    advance(hours=2, minutes=1)
    refresh_pings()
    run_rules()
    rows = _alert_rows(client)
    for key in [(MH, "held_at_hub"), (KA25, "held_at_hub"), (KA25, "departure_delayed")]:
        assert (rows[key]["owner_role"], rows[key]["is_escalated"]) == ("fleet_manager", True)
    assert (
        rows[(KA01, "stopped_on_route")]["owner_role"],
        rows[(KA01, "stopped_on_route")]["is_escalated"],
    ) == ("fleet_manager", False)
    assert (
        client.get("/kpis").json()["escalated_alerts"] == 4
    )  # road alert is not an escalation yet

    advance(hours=2)
    refresh_pings()
    run_rules()
    rows = _alert_rows(client)
    for key in [
        (MH, "held_at_hub"),
        (KA25, "held_at_hub"),
        (KA25, "departure_delayed"),
        (KA22, "ready_not_dispatched"),
        (KA01, "stopped_on_route"),
    ]:
        assert (
            rows[key]["owner_role"],
            rows[key]["escalation_level"],
            rows[key]["is_escalated"],
        ) == ("director", 2, True)


def test_api_kpi_reason_counts_follow_a_reason_on_an_idle_truck(client):
    update(Alert, alert_ids()[(MH, HELD)], reason=DelayReason.NO_DRIVER)
    kpis = client.get("/kpis").json()
    assert kpis["delay_reason_counts"]["no_driver"] == 1
    assert kpis["reason_pending"] == kpis["idle_trucks"] - 1
