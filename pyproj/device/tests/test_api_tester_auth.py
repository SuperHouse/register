import pytest
from django.db import IntegrityError

from device.api import router
from device.tests.test_api import TestClientWithAuth
from device.tests.test_clients_only_see_own_data import create_users_and_user_data
from device.models import Design, DeviceEvent
from device.tests.test_design_assets_api import design_assets
from reflow.models import Oven, OvenType
from testing.models import Tester


@pytest.mark.django_db
def test_tester_api_key_authenticates_on_program_endpoint(create_users_and_user_data):
    data = create_users_and_user_data
    u1d = data['user1_device']

    tester = Tester.objects.create(name='Testomatic Bench 1')
    tester.regenerate_api_key()

    api_client = TestClientWithAuth(router, tester.api_key)
    response = api_client.post('post_device_program', kwargs={'device_pk': u1d.pk}, json={'sw_version': '1.0.0'})
    assert response.status_code == 200

    event = u1d.deviceevent_set.get(event_type='SW_VERSION')
    assert event.created_by_tester == tester
    assert event.created_by_user is None


@pytest.fixture
def tester_client(db):
    tester = Tester.objects.create(name='Testomatic Bench 1')
    tester.regenerate_api_key()
    return TestClientWithAuth(router, tester.api_key)


def test_tester_key_lists_every_design(create_users_and_user_data, tester_client):
    response = tester_client.get('get_designs')
    assert response.status_code == 200
    ids = {entry['id'] for entry in response.json()}
    assert len(ids) > 1
    assert ids == set(Design.objects.values_list('pk', flat=True))


def test_tester_key_lists_design_assets_except_internal(design_assets, tester_client):
    response = tester_client.get('list_design_assets')
    assert response.status_code == 200
    assert {entry['id'] for entry in response.json()} == {
        design_assets['top'].pk, design_assets['other_top'].pk}


def test_tester_key_downloads_design_assets_except_internal(design_assets, tester_client):
    response = tester_client.get('download_design_asset', kwargs={'asset_id': design_assets['top'].pk})
    assert response.status_code == 200
    response = tester_client.get('download_design_asset', kwargs={'asset_id': design_assets['internal_doc'].pk})
    assert response.status_code == 403


def test_oven_key_rejected_on_tester_endpoints(create_users_and_user_data):
    device = create_users_and_user_data['user1_device']
    oven_type = OvenType.objects.create(name='R350', zone_count=1, zone_layout=[], sv_max=300,
                                        belt_hz_min=1, belt_hz_max=50)
    oven = Oven.objects.create(name='Oven 1', oven_type=oven_type)
    oven.regenerate_api_key()
    api_client = TestClientWithAuth(router, oven.api_key)

    response = api_client.post('post_device_program', kwargs={'device_pk': device.pk}, json={'sw_version': '1.0.0'})
    assert response.status_code == 401
    assert not device.deviceevent_set.filter(event_type='SW_VERSION').exists()
    assert api_client.get('get_designs').status_code == 401
    assert api_client.get('list_design_assets').status_code == 401


@pytest.mark.django_db
def test_tester_key_rejected_on_user_only_endpoints(create_users_and_user_data):
    tester = Tester.objects.create(name='Testomatic Bench 1')
    tester.regenerate_api_key()

    api_client = TestClientWithAuth(router, tester.api_key)
    response = api_client.get('get_clients')
    assert response.status_code == 401


@pytest.mark.django_db
def test_deviceevent_single_creator_constraint(create_users_and_user_data):
    data = create_users_and_user_data
    u1d = data['user1_device']
    tester = Tester.objects.create(name='Testomatic Bench 1')

    event = DeviceEvent(device=u1d, event_type='NOTE', description='both set')
    event.created_by_user = data['user1']
    event.created_by_tester = tester

    with pytest.raises(IntegrityError):
        event.save()
