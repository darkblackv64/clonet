"""The assistant's "my projects" / "team projects" views (services.team_views).
Found missing in a simulation: asked "which of my projects need attention?", the
assistant could not see the user's Projects at all, and a head of sales could not
ask about reps. Real Postgres; skipped without TEST_DATABASE_URL."""

import os

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import chat_sessions as sessions_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from services import team_views
from tests.test_admin_overview import _old_deal
from tests.test_admin_overview import _team

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


class TestAttentionReasons:
    NOW = __import__('datetime').datetime(2026, 10, 19, tzinfo=__import__('datetime').timezone.utc)

    def _call(self, memory=None, **kw):
        from uuid import uuid4
        base = dict(quiet=False, days_quiet=0, role='owner', snapshot=team_views.crm_snapshot(memory, self.NOW),
                    handoff=None, user_id=uuid4(), from_name=None, now=self.NOW)
        base.update(kw)
        return team_views.attention(**base)

    def _mem(self, *deals):
        return {'hubspot': {'deals': list(deals)}}

    def test_nothing_to_flag_scores_zero(self):
        assert self._call() == (0, [])

    def test_quiet_close_date_and_proposal_all_show_up_with_plain_reasons(self):
        score, reasons = self._call(self._mem(
            {'stage_label': 'Proposal sent', 'amount': 90000, 'is_closed': False, 'close_date': '2026-10-25'}),
            quiet=True, days_quiet=12)
        assert score > 40
        assert 'no activity for 12 days' in reasons and 'next deal closes in 6 days ($90,000)' in reasons
        assert any('proposal sent' in r for r in reasons) and any('large open pipeline' in r for r in reasons)

    def test_a_closed_deal_is_not_flagged_for_its_close_date(self):
        assert self._call(self._mem({'is_closed': True, 'close_date': '2026-01-01', 'amount': 99999})) == (0, [])

    def test_a_passed_close_date_is_flagged_with_how_long(self):
        reasons = self._call(self._mem({'stage_label': 'Contract Sent', 'is_closed': False, 'close_date': '2026-10-01'}))[1]
        assert reasons == ['1 open deal is past the close date (oldest by 18 days)']

    def test_a_fresh_handoff_to_me_is_flagged_but_not_one_to_someone_else_or_an_old_one(self):
        from datetime import timedelta
        from types import SimpleNamespace
        from uuid import uuid4
        me, other = uuid4(), uuid4()
        fresh = SimpleNamespace(to_user_id=me, created_at=self.NOW - timedelta(days=1))
        assert self._call(handoff=fresh, user_id=me, from_name='Ana (SDR)')[1] == ['handed to you from Ana (SDR) 1d ago']
        assert self._call(handoff=fresh, user_id=other)[1] == []
        old = SimpleNamespace(to_user_id=me, created_at=self.NOW - timedelta(days=9))
        assert self._call(handoff=old, user_id=me)[1] == []
        assert self._call(handoff=fresh, user_id=me, role='collaborator')[1] == []


class TestSnapshotWithSeveralDeals:
    """Found with a real HubSpot portal. One company had a stale deal long past its close date
    next to a live $210k contract; another had a deal already won listed first. Looking at a
    single deal gave the wrong headline both times."""

    NOW = TestAttentionReasons.NOW

    def test_an_open_deal_wins_over_a_closed_one_listed_first(self):
        mem = {'hubspot': {'deals': [
            {'stage_label': 'Closed Won', 'amount': 58000, 'is_closed': True, 'close_date': '2026-09-21'},
            {'stage_label': 'Appointment Scheduled', 'amount': 27500, 'is_closed': False, 'close_date': '2026-11-15'}]}}
        snap = team_views.crm_snapshot(mem, self.NOW)
        assert snap['stage'] == 'Appointment Scheduled' and snap['closed'] is False
        assert snap['open_deals'] == 1 and snap['open_amount'] == 27500

    def test_the_catalyst_case_a_stale_small_deal_does_not_hide_the_live_big_one(self):
        mem = {'hubspot': {'deals': [
            {'stage_label': 'Contract Sent', 'amount': 210000, 'is_closed': False, 'close_date': '2026-11-05T00:00:00Z'},
            {'stage_label': 'Qualified To Buy', 'amount': 31000, 'is_closed': False, 'close_date': '2026-11-20T00:00:00Z'},
            {'stage_label': 'Contract Sent', 'amount': 34000, 'is_closed': False, 'close_date': '2026-09-12T00:00:00Z'},
            {'stage_label': 'Closed Lost', 'amount': 47000, 'is_closed': True, 'close_date': '2026-09-15T00:00:00Z'}]}}
        snap = team_views.crm_snapshot(mem, self.NOW)
        assert snap['amount'] == 210000 and snap['stage'] == 'Contract Sent'          # headline = the big live deal
        assert snap['open_deals'] == 3 and snap['open_amount'] == 275000
        assert snap['overdue_open_deals'] == 1 and snap['oldest_overdue_days'] == 37  # the stale one is still reported
        assert (snap['next_close_date'], snap['days_to_next_close'], snap['next_close_amount']) == ('2026-11-05', 17, 210000)
        assert snap['days_to_close'] == 17  # no date arithmetic left for the assistant
        reasons = TestAttentionReasons()._call(mem)[1]
        assert reasons[0].startswith('1 open deal is past the close date (oldest by 37 days)')
        assert 'next deal closes in 17 days ($210,000)' in reasons

    def test_only_when_nothing_is_open_does_it_report_closed(self):
        mem = {'hubspot': {'deals': [{'stage_label': 'Closed Lost', 'is_closed': True, 'close_date': '2026-10-06'}]}}
        snap = team_views.crm_snapshot(mem, self.NOW)
        assert snap['closed'] is True and snap['open_deals'] == 0 and snap['open_amount'] is None
        assert snap['days_to_close'] is None and snap['next_close_date'] is None


class TestCrmSnapshot:
    def test_reads_stage_and_amount_from_hubspot_or_salesforce_memory(self):
        hs = {'hubspot': {'deals': [{'stage_label': 'Negotiation', 'amount': 5, 'is_closed': False}]}}
        snap = team_views.crm_snapshot(hs)
        assert (snap['crm'], snap['stage'], snap['amount'], snap['closed'], snap['open_deals']) == ('hubspot', 'Negotiation', 5, False, 1)
        sf = {'salesforce': {'opportunities': [{'stage_name': 'Proposal', 'amount': 9}]}}
        assert team_views.crm_snapshot(sf)['stage'] == 'Proposal'

    def test_empty_when_there_is_no_crm_data(self):
        assert team_views.crm_snapshot(None) == {} and team_views.crm_snapshot({'gmail': {'private': True}}) == {}


@pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')
class TestMyProjects:
    async def test_quiet_ones_come_first_and_carry_owner_role_stage_and_handoff_note(self, db):
        boss, sdr, ae = await _team(db)
        await _old_deal(db, sdr, days_quiet=20, name='Quiet deal')
        fresh = await deals_repo.create(db, user_id=sdr.user_id, name='Fresh deal')
        fid = fresh.id
        await deals_repo.set_memory(db, deal=fresh, memory={'hubspot': {'deals': [{'stage_label': 'Proposal sent', 'amount': 27000}]}})
        await team_repo.handoff(db, deal_id=fid, actor_id=sdr.user_id, to_user_id=ae.user_id,
                                note='Prefers email. Send the SOC2 report.')
        out = await team_views.my_projects(db, user_id=sdr.user_id)
        assert [p['name'] for p in out['projects']] == ['Quiet deal', 'Fresh deal']
        assert out['quiet_count'] == 1 and out['total_matching'] == 2 and out['needing_attention'] == 1
        assert out['projects'][0]['attention_reasons'][0].startswith('no activity for 20 days')
        assert '_score' not in out['projects'][0]
        q, f = out['projects']
        assert q['quiet'] and q['days_quiet'] >= 20 and q['my_role'] == 'owner'
        assert f['my_role'] == 'collaborator' and f['stage'] == 'Proposal sent' and f['amount'] == 27000
        assert f['latest_handoff']['note'] == 'Prefers email. Send the SOC2 report.'
        assert 'Ae' in (f['owner'] or '') or 'AE' in (f['owner'] or '')

    async def test_filters_and_a_recent_chat_clears_the_quiet_flag(self, db):
        boss, sdr, _ = await _team(db)
        deal_id = await _old_deal(db, sdr, days_quiet=30, name='Acme renewal')
        await _old_deal(db, sdr, days_quiet=1, name='Other')
        assert (await team_views.my_projects(db, user_id=sdr.user_id, quiet_only=True))['total_matching'] == 1
        assert (await team_views.my_projects(db, user_id=sdr.user_id, query='acme'))['total_matching'] == 1
        await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=deal_id)
        assert (await team_views.my_projects(db, user_id=sdr.user_id, quiet_only=True))['total_matching'] == 0

    async def test_only_the_callers_own_projects_appear(self, db):
        boss, sdr, ae = await _team(db)
        await deals_repo.create(db, user_id=ae.user_id, name='Someone elses')
        assert (await team_views.my_projects(db, user_id=sdr.user_id))['total_matching'] == 0


@pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')
class TestTeamViews:
    async def test_a_non_admin_is_refused_team_wide_questions(self, db):
        boss, sdr, _ = await _team(db)
        with pytest.raises(team_views.NotAdminError):
            await team_views.team_projects(db, user_id=sdr.user_id)
        with pytest.raises(team_views.NotAdminError):
            await team_views.team_project_detail(db, user_id=sdr.user_id, name_query='x')

    async def test_admin_sees_every_project_with_owner_and_a_per_owner_breakdown(self, db):
        boss, sdr, ae = await _team(db)
        await _old_deal(db, sdr, days_quiet=25, name='Quiet SDR deal')
        await deals_repo.create(db, user_id=ae.user_id, name='AE deal')
        out = await team_views.team_projects(db, user_id=boss.user_id)
        assert out['team_totals'] == {'projects': 2, 'quiet': 1} and out['needing_attention'] == 1
        assert out['projects'][0]['name'] == 'Quiet SDR deal' and out['projects'][0]['owner_function'] == 'sdr'
        assert {(o['owner'], o['quiet']) for o in out['per_owner']} == {(sdr.email.split('@')[0], 1), (ae.email.split('@')[0], 0)}
        only = await team_views.team_projects(db, user_id=boss.user_id, owner_query=sdr.email.split('@')[0])
        assert only['total_matching'] == 1

    async def test_admin_rows_carry_crm_stage_and_are_ranked_by_attention_not_just_quiet(self, db):
        boss, sdr, ae = await _team(db)
        calm = await deals_repo.create(db, user_id=sdr.user_id, name='Calm')
        soon = await deals_repo.create(db, user_id=ae.user_id, name='Closing soon')
        await deals_repo.set_memory(db, deal=calm, memory={'hubspot': {'deals': [
            {'stage_label': 'Qualified', 'amount': 1000, 'is_closed': False, 'close_date': '2099-01-01'}]}})
        from datetime import datetime, timedelta, timezone
        near = (datetime.now(timezone.utc) + timedelta(days=4)).strftime('%Y-%m-%d')
        await deals_repo.set_memory(db, deal=soon, memory={'hubspot': {'deals': [
            {'stage_label': 'Contract Sent', 'amount': 90000, 'is_closed': False, 'close_date': near}]}})
        out = await team_views.team_projects(db, user_id=boss.user_id)
        first = out['projects'][0]
        assert first['name'] == 'Closing soon' and first['stage'] == 'Contract Sent'
        assert any('next deal closes in' in r for r in first['attention_reasons']) and first['amount'] == 90000
        assert out['projects'][1]['needs_attention'] is False

    async def test_another_orgs_admin_sees_nothing_of_this_team(self, db):
        boss, sdr, _ = await _team(db)
        other_boss, _, _ = await _team(db)
        await deals_repo.create(db, user_id=sdr.user_id, name='Ours')
        assert (await team_views.team_projects(db, user_id=other_boss.user_id))['total_matching'] == 0

    async def test_detail_finds_one_project_lists_ambiguity_and_hides_mail_and_slack(self, db):
        boss, sdr, ae = await _team(db)
        d = await deals_repo.create(db, user_id=sdr.user_id, name='Acme - Negotiation', company_name='Acme')
        did = d.id
        await deals_repo.set_memory(db, deal=d, memory={
            'hubspot': {'deals': [{'stage_label': 'Negotiation'}]},
            'gmail': {'private': True, 'matches': 3, 'note': 'x'}})
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id, note='Legal is reviewing')
        await deals_repo.create(db, user_id=ae.user_id, name='Acme - Expansion', company_name='Acme')
        many = await team_views.team_project_detail(db, user_id=boss.user_id, name_query='acme')
        assert many['ambiguous'] and len(many['matches']) == 2
        one = await team_views.team_project_detail(db, user_id=boss.user_id, name_query='negotiation')
        assert one['handoffs'][0]['note'] == 'Legal is reviewing'
        assert 'gmail' not in one['crm_facts'] and 'hubspot' in one['crm_facts']
        assert 'Not shared' in one['email_and_slack']
        missing = await team_views.team_project_detail(db, user_id=boss.user_id, name_query='nothing')
        assert 'No project' in missing['error']


class TestToolOutputFitsTheBudget:
    def test_long_lists_are_shortened_to_valid_json_not_cut_mid_string(self):
        import json
        from agents.team_tool import fit
        rows = [{'name': f'Project {i}', 'note': 'x' * 300} for i in range(40)]
        text = fit({'total': 40, 'projects': rows}, limit=3000)
        data = json.loads(text)  # must still parse
        assert len(text) <= 3000 and 0 < len(data['projects']) < 40
        assert data['showing'] == len(data['projects']) and 'shortened' in data['note']

    def test_short_results_pass_through_untouched(self):
        import json
        from agents.team_tool import fit
        assert json.loads(fit({'projects': [{'n': 1}]})) == {'projects': [{'n': 1}]}


class TestContactDetailsAreStripped:
    def test_emails_and_phones_are_removed_but_names_and_titles_stay(self):
        crm = {'hubspot': {'contacts': [{'name': 'Pat', 'title': 'VP', 'email': 'pat@x.invalid', 'phone': '555'}],
                           'deals': [{'stage_label': 'Qualified'}]}}
        out = team_views.strip_contact_details(crm)
        assert out['hubspot']['contacts'] == [{'name': 'Pat', 'title': 'VP'}]
        assert out['hubspot']['deals'] == [{'stage_label': 'Qualified'}]
        assert 'pat@x.invalid' not in str(out)
