import pytest


@pytest.mark.parametrize(('value', 'expected'), [
    (60, 60),
    ('60', 60),
    ('60분', 60),
    (' 60 분 ', 60),
    ('1시간', 60),
    ('1시간 30분', 90),
    ('1.5시간', 90),
    ('1.2시간', 72),
])
def test_duration_input_is_normalized_to_integer_minutes(value, expected):
    from serinder_agent.v3.input_values import normalize_duration_minutes

    assert normalize_duration_minutes(value) == expected


@pytest.mark.parametrize('value', [None, True, False, '', '0분', '-30분', '1.333시간', {}, []])
def test_invalid_duration_input_has_a_public_message(value):
    from serinder_agent.v3.input_values import InputValueError, normalize_duration_minutes

    with pytest.raises(InputValueError, match='30분 또는 1시간'):
        normalize_duration_minutes(value)


@pytest.mark.parametrize(('start', 'duration'), [
    ('2026-09-20T12:10:00+09:00', 60),
    ('2026-09-20T12:00:00+09:00', 45),
])
def test_schedule_grid_validation_explains_the_30_minute_rule(start, duration):
    from serinder_agent.v3.input_values import InputValueError, validate_schedule_grid

    with pytest.raises(InputValueError, match='30분 단위'):
        validate_schedule_grid(start=start, duration=duration)
