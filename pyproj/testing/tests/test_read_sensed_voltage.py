"""The READ_SENSED_VOLTAGE Test Step type (register#173): a signal read through a voltage
divider on an IOMOD analog input."""
import pytest
from django.urls import reverse

from crm.models import Org
from device.models import Design
from testing.forms import TestStepForm
from testing.models import TestStep, TestSuite

VALID = {
    'step_type': TestStep.READ_SENSED_VOLTAGE, 'name': 'VBUS', 'iomod': 'B', 'pin': '3',
    'r_upper_ohms': '20000', 'r_lower_ohms': '10000', 'min_v': '4.75', 'max_v': '5.25',
}


@pytest.fixture
def suite():
    org = Org.objects.create(company_name='Sensed Org')
    design = Design.objects.create(client=org, sku='SV1', name='Sensed Design', hw_version='1.0')
    return TestSuite.objects.create(design=design, version=1)


def test_step_type_has_a_label_and_a_colour():
    assert dict(TestStep.STEP_TYPE_CHOICES)[TestStep.READ_SENSED_VOLTAGE] == 'Read Sensed Voltage'
    assert TestStep.READ_SENSED_VOLTAGE in TestStep.STEP_TYPE_COLORS
    assert TestStep.READ_SENSED_VOLTAGE not in TestStep.DOCKET_DEFAULT_OFF_STEP_TYPES


@pytest.mark.django_db
def test_config_summary(suite):
    step = TestStep.objects.create(
        suite=suite, step_type=TestStep.READ_SENSED_VOLTAGE, name='VBUS',
        config={'iomod': 'B', 'pin': '3', 'r_upper_ohms': 20000, 'r_lower_ohms': 10000, 'min_v': 4.75, 'max_v': 5.25},
    )
    assert step.get_config_summary() == 'IOMOD B Pin 3 via 20k/10k: 4.75–5.25 V'


@pytest.mark.parametrize('ohms, text', [
    (470, '470'), (1000, '1k'), (4700, '4.7k'), (20000, '20k'), (1000000, '1M'), (2200000, '2.2M'), (None, '?'),
])
def test_ohms_summary(ohms, text):
    assert TestStep._ohms_summary(ohms) == text


@pytest.mark.django_db
def test_form_saves_the_config():
    form = TestStepForm(data=VALID)

    assert form.is_valid(), form.errors
    assert form.cleaned_data['config'] == {
        'iomod': 'B', 'pin': '3', 'r_upper_ohms': 20000, 'r_lower_ohms': 10000, 'min_v': 4.75, 'max_v': 5.25,
    }


@pytest.mark.django_db
@pytest.mark.parametrize('field', ['iomod', 'pin', 'r_upper_ohms', 'r_lower_ohms', 'min_v', 'max_v'])
def test_form_requires_every_field(field):
    form = TestStepForm(data={**VALID, field: ''})

    assert not form.is_valid()
    assert field in form.errors


@pytest.mark.django_db
@pytest.mark.parametrize('field', ['r_upper_ohms', 'r_lower_ohms'])
def test_form_refuses_a_resistor_of_zero(field):
    form = TestStepForm(data={**VALID, field: '0'})

    assert not form.is_valid()
    assert field in form.errors


@pytest.mark.django_db
@pytest.mark.parametrize('min_v, max_v', [('5.25', '4.75'), ('5', '5')])
def test_form_refuses_a_window_that_cannot_pass(min_v, max_v):
    form = TestStepForm(data={**VALID, 'min_v': min_v, 'max_v': max_v})

    assert not form.is_valid()
    assert 'max_v' in form.errors


@pytest.mark.django_db
def test_rail_voltage_step_still_allows_any_window():
    form = TestStepForm(data={'step_type': TestStep.READ_RAIL_VOLTAGE, 'name': 'Rail', 'rail': '5V',
                              'min_v': '5', 'max_v': '5'})

    assert form.is_valid(), form.errors


@pytest.mark.django_db
def test_edit_page_shows_and_saves_the_divider(client, django_user_model, suite):
    client.force_login(django_user_model.objects.create_user(email='sv@example.com', password='x', is_staff=True))
    suite.status = TestSuite.DRAFT
    suite.save()
    step = TestStep.objects.create(suite=suite, step_type=TestStep.READ_SENSED_VOLTAGE, name='VBUS',
                                   config={'schema_version': TestStep.CONFIG_SCHEMA_VERSION})

    page = client.get(reverse('testing:test_step_edit', args=[step.pk])).content.decode()
    assert 'Upper resistor' in page
    assert 'data-step-type-fields="READ_SENSED_VOLTAGE"' in page

    response = client.post(reverse('testing:test_step_edit', args=[step.pk]), {**VALID, 'include_on_docket': 'on'})

    assert response.status_code == 302
    step.refresh_from_db()
    assert step.config['r_upper_ohms'] == 20000
    assert step.config['max_v'] == 5.25
