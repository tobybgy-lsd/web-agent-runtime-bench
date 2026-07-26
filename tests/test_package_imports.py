def test_failure_doctor_imports():
    import failure_doctor

    assert failure_doctor is not None


def test_failure_doctor_rpa_web_imports():
    import failure_doctor.rpa_web

    assert failure_doctor.rpa_web is not None
