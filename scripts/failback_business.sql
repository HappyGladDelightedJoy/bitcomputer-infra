SELECT 'waiting.patient' AS check_name, COUNT(*) AS orphan_count
FROM waiting child LEFT JOIN patient parent ON parent.id = child.patient_id WHERE parent.id IS NULL
UNION ALL SELECT 'waiting.dept', COUNT(*)
FROM waiting child LEFT JOIN dept parent ON parent.id = child.dept_id WHERE parent.id IS NULL
UNION ALL SELECT 'history.patient', COUNT(*)
FROM history child LEFT JOIN patient parent ON parent.id = child.patient_id WHERE parent.id IS NULL
UNION ALL SELECT 'history.employee', COUNT(*)
FROM history child LEFT JOIN employee parent ON parent.id = child.employee_id WHERE parent.id IS NULL
UNION ALL SELECT 'history.dept', COUNT(*)
FROM history child LEFT JOIN dept parent ON parent.id = child.dept_id WHERE parent.id IS NULL
UNION ALL SELECT 'history_disease.history', COUNT(*)
FROM history_disease child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'history_diagnose.history', COUNT(*)
FROM history_diagnose child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'medical_certificate.history', COUNT(*)
FROM medical_certificate child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'prescription_feedback.history', COUNT(*)
FROM prescription_feedback child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'prescription_feedback.history_diagnose', COUNT(*)
FROM prescription_feedback child LEFT JOIN history_diagnose parent ON parent.id = child.history_diagnose_id
WHERE child.history_diagnose_id IS NOT NULL AND parent.id IS NULL
UNION ALL SELECT 'prescription_feedback.diagnose', COUNT(*)
FROM prescription_feedback child LEFT JOIN diagnose parent ON parent.id = child.prescription_id
WHERE child.prescription_id IS NOT NULL AND parent.id IS NULL
UNION ALL SELECT 'radiology_report.patient', COUNT(*)
FROM radiology_report child LEFT JOIN patient parent ON parent.id = child.patient_id WHERE parent.id IS NULL
UNION ALL SELECT 'radiology_report.employee', COUNT(*)
FROM radiology_report child LEFT JOIN employee parent ON parent.id = child.employee_id WHERE parent.id IS NULL
UNION ALL SELECT 'radiology_report.dept', COUNT(*)
FROM radiology_report child LEFT JOIN dept parent ON parent.id = child.dept_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_job.history', COUNT(*)
FROM validation_job child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_job.patient', COUNT(*)
FROM validation_job child LEFT JOIN patient parent ON parent.id = child.patient_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_job.employee', COUNT(*)
FROM validation_job child LEFT JOIN employee parent ON parent.id = child.employee_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_job.dept', COUNT(*)
FROM validation_job child LEFT JOIN dept parent ON parent.id = child.dept_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_event.history', COUNT(*)
FROM validation_event child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_result.event', COUNT(*)
FROM validation_result child LEFT JOIN validation_event parent ON parent.id = child.event_id WHERE parent.id IS NULL
UNION ALL SELECT 'validation_result.history', COUNT(*)
FROM validation_result child LEFT JOIN history parent ON parent.id = child.history_id WHERE parent.id IS NULL
UNION ALL SELECT 'certificate_job.history', COUNT(*)
FROM certificate_job child LEFT JOIN history parent ON parent.id = child.history_id
WHERE child.history_id IS NOT NULL AND parent.id IS NULL;
