"""IOMOD type and VDD on Test Module Types (register#174): the model, the edit page, and the
test-modules/{id}/ API endpoint that a tester reads before a run."""
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.urls import reverse

from device.tests.test_api import TestClientWithAuth
from device.tests.test_clients_only_see_own_data import create_users_and_user_data, staff_api_key
from reflow.models import Oven, OvenType
from testing.api import router
from testing.models import Tester, TestModule, TestModuleType, TestModuleTypeIOMOD, TestStep


@pytest.fixture
def staff_user(django_user_model):
    return django_user_model.objects.create_user(email='iomod-staff@example.com', password='staffy', is_staff=True)


@pytest.fixture
def plain_user(django_user_model):
    return django_user_model.objects.create_user(email='iomod-plain@example.com', password='plainy')


@pytest.fixture
def module_type():
    return TestModuleType.objects.create(name='AQS fixture', version='2')


@pytest.fixture
def module(module_type):
    return TestModule.objects.create(module_type=module_type)


def _vdd(module_type):
    return {iomod.position: iomod.vdd for iomod in module_type.iomods.all()}


def _post_vdd(client, module_type, values, types=None):
    """POST the IOMOD form with every position, 'Not set' for any not in `values` / `types`."""
    data = {f'vdd_{position}': values.get(position, '') for position, _label in TestStep.IOMOD_CHOICES}
    data |= {f'type_{position}': (types or {}).get(position, '') for position, _label in TestStep.IOMOD_CHOICES}
    return client.post(reverse('testing:test_module_type_iomod_save', args=[module_type.pk]), data)


# ---- model ----


@pytest.mark.django_db
def test_one_row_per_position_per_module_type(module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))

    with pytest.raises(IntegrityError):
        TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('3.3'))


@pytest.mark.django_db
def test_positions_are_the_test_step_iomod_choices():
    field = TestModuleTypeIOMOD._meta.get_field('position')
    assert field.choices == TestStep.IOMOD_CHOICES


@pytest.mark.django_db
def test_deleting_a_module_type_deletes_its_iomods(module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))

    module_type.delete()

    assert not TestModuleTypeIOMOD.objects.exists()


# ---- edit page ----


@pytest.mark.django_db
def test_edit_page_shows_every_position_not_set_at_first(client, staff_user, module_type):
    client.force_login(staff_user)

    response = client.get(reverse('testing:test_module_type_edit', args=[module_type.pk]))

    assert response.status_code == 200
    form = response.context['iomod_form']
    assert [position for position, _type, _vdd in form.slots()] == [p for p, _l in TestStep.IOMOD_CHOICES]
    assert all(type_.value() == '' and vdd.value() == '' for _position, type_, vdd in form.slots())


@pytest.mark.django_db
def test_save_sets_vdd_values(client, staff_user, module_type):
    client.force_login(staff_user)

    response = _post_vdd(client, module_type, {'B': '5.0', 'F': '3.3'})

    assert response.status_code == 302
    assert _vdd(module_type) == {'B': Decimal('5.0'), 'F': Decimal('3.3')}


@pytest.mark.django_db
def test_edit_page_shows_saved_values(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(
        module_type=module_type, position='B', iomod_type='AD5593R', vdd=Decimal('5.0'))
    client.force_login(staff_user)

    response = client.get(reverse('testing:test_module_type_edit', args=[module_type.pk]))

    slots = {position: (type_.value(), vdd.value())
             for position, type_, vdd in response.context['iomod_form'].slots()}
    assert slots['B'] == ('AD5593R', '5.0')
    assert slots['A'] == ('', '')


@pytest.mark.django_db
def test_save_changes_a_value(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    client.force_login(staff_user)

    _post_vdd(client, module_type, {'B': '3.3'})

    assert _vdd(module_type) == {'B': Decimal('3.3')}


@pytest.mark.django_db
def test_not_set_deletes_the_row(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    client.force_login(staff_user)

    _post_vdd(client, module_type, {})

    assert _vdd(module_type) == {}


@pytest.mark.django_db
def test_save_sets_type_and_vdd_independently(client, staff_user, module_type):
    client.force_login(staff_user)

    _post_vdd(client, module_type, {'B': '5.0', 'C': '3.3'}, types={'A': 'MCP23008', 'B': 'AD5593R'})

    assert {i.position: (i.iomod_type, i.vdd) for i in module_type.iomods.all()} == {
        'A': ('MCP23008', None),
        'B': ('AD5593R', Decimal('5.0')),
        'C': ('', Decimal('3.3')),
    }


@pytest.mark.django_db
def test_an_unknown_type_changes_nothing(client, staff_user, module_type):
    client.force_login(staff_user)

    _post_vdd(client, module_type, {'B': '5.0'}, types={'A': 'NOPE'})

    assert not module_type.iomods.exists()


@pytest.mark.django_db
def test_an_invalid_value_changes_nothing(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    client.force_login(staff_user)

    _post_vdd(client, module_type, {'B': '12', 'F': '3.3'})

    assert _vdd(module_type) == {'B': Decimal('5.0')}


@pytest.mark.django_db
def test_save_is_staff_only(client, plain_user, module_type):
    client.force_login(plain_user)

    response = _post_vdd(client, module_type, {'B': '5.0'})

    assert response.status_code == 302
    assert _vdd(module_type) == {}


@pytest.mark.django_db
def test_save_is_post_only(client, staff_user, module_type):
    client.force_login(staff_user)

    response = client.get(reverse('testing:test_module_type_iomod_save', args=[module_type.pk]))

    assert response.status_code == 405


@pytest.mark.django_db
def test_list_page_shows_positions_with_a_vdd(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='F', vdd=Decimal('3.3'))
    client.force_login(staff_user)

    response = client.get(reverse('testing:test_module_type_list'))

    assert 'B: 5 V, F: 3.3 V' in response.content.decode()


@pytest.mark.django_db
def test_list_page_shows_types(client, staff_user, module_type):
    TestModuleTypeIOMOD.objects.create(
        module_type=module_type, position='B', iomod_type='AD5593R', vdd=Decimal('5.0'))
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='F', iomod_type='SERIAL_WOMBAT_8B')
    client.force_login(staff_user)

    response = client.get(reverse('testing:test_module_type_list'))

    assert 'B: AD5593R 5 V, F: Serial Wombat 8B' in response.content.decode()


# ---- API ----


@pytest.fixture
def tester_key():
    tester = Tester.objects.create(name='Testomatic Bench 1')
    return tester.regenerate_api_key()


@pytest.mark.django_db
def test_api_gives_the_module_type_and_set_positions_only(staff_api_key, module_type, module):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='F', vdd=Decimal('3.3'))
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='C', iomod_type='AD5593R', vdd=None)

    response = TestClientWithAuth(router, staff_api_key).get('get_test_module', kwargs={'module_id': module.pk})

    assert response.status_code == 200
    assert response.json() == {
        'id': module.pk,
        'notes': '',
        'module_type': {
            'id': module_type.pk,
            'name': 'AQS fixture',
            'version': '2',
            'iomods': [
                {'position': 'B', 'vdd': 5.0},
                {'position': 'F', 'vdd': 3.3},
            ],
            # C has a type and no VDD: it must not be in iomods, because older testers would
            # store a null VDD.
            'iomod_types': [{'position': 'C', 'type': 'AD5593R'}],
        },
    }


@pytest.mark.django_db
def test_api_accepts_a_tester_key(tester_key, module):
    response = TestClientWithAuth(router, tester_key).get('get_test_module', kwargs={'module_id': module.pk})

    assert response.status_code == 200
    assert response.json()['module_type']['iomods'] == []


@pytest.mark.django_db
def test_api_refuses_a_non_staff_user_key(create_users_and_user_data, module):
    api_client = TestClientWithAuth(router, create_users_and_user_data['api-key'])

    response = api_client.get('get_test_module', kwargs={'module_id': module.pk})

    assert response.status_code == 403


@pytest.mark.django_db
def test_api_refuses_an_oven_key(module):
    oven = Oven.objects.create(name='Reflow 1', oven_type=OvenType.objects.get(name='Torch R350'))
    oven.regenerate_api_key()

    response = TestClientWithAuth(router, oven.api_key).get('get_test_module', kwargs={'module_id': module.pk})

    assert response.status_code == 401


@pytest.mark.django_db
def test_api_unknown_module_is_404(staff_api_key):
    response = TestClientWithAuth(router, staff_api_key).get('get_test_module', kwargs={'module_id': 9999})

    assert response.status_code == 404


@pytest.mark.django_db
def test_api_lists_every_module_with_its_iomods(staff_api_key, module_type, module):
    TestModuleTypeIOMOD.objects.create(module_type=module_type, position='B', vdd=Decimal('5.0'))
    other_type = TestModuleType.objects.create(name='Bare fixture', version='1')
    other = TestModule.objects.create(module_type=other_type, notes='Spare, shelf 3')

    response = TestClientWithAuth(router, staff_api_key).get('list_test_modules')

    assert response.status_code == 200
    assert [(m['id'], m['notes'], m['module_type']['name'], m['module_type']['iomods']) for m in response.json()] == [
        (module.pk, '', 'AQS fixture', [{'position': 'B', 'vdd': 5.0}]),
        (other.pk, 'Spare, shelf 3', 'Bare fixture', []),
    ]


@pytest.mark.django_db
def test_api_list_accepts_a_tester_key(tester_key, module):
    response = TestClientWithAuth(router, tester_key).get('list_test_modules')

    assert response.status_code == 200
    assert [m['id'] for m in response.json()] == [module.pk]


@pytest.mark.django_db
def test_api_list_refuses_a_non_staff_user_key(create_users_and_user_data):
    api_client = TestClientWithAuth(router, create_users_and_user_data['api-key'])

    assert api_client.get('list_test_modules').status_code == 403
