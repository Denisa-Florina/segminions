import io

from flask import Blueprint, jsonify, request, send_file

from app.core.security import current_doctor_id, require_authentication
from app.schemas.common import validate_input
from app.schemas.patient import PatientCreate, PatientDetail, PatientSummary
from app.services.patient_service import patient_service
from app.storage.file_storage import MASK, SCAN

patients_bp = Blueprint("patients", __name__, url_prefix="/api/patients")
patients_bp.before_request(require_authentication)


@patients_bp.get("/", strict_slashes=False)
def list_patients():
    patients = patient_service.list_for_doctor(current_doctor_id())
    return jsonify({"patients": [PatientSummary.from_db(p).to_json() for p in patients]}), 200


@patients_bp.get("/<patient_id>")
def get_patient(patient_id):
    patient = patient_service.get(patient_id, current_doctor_id())
    return jsonify({"patient": PatientDetail.from_db(patient).to_json()}), 200


@patients_bp.post("/", strict_slashes=False)
def create_patient():
    # The owner is always the authenticated doctor, never a value sent by the client.
    data = validate_input(PatientCreate, {
        "name": request.form.get("name"),
        "age": request.form.get("age"),
        "doctor_id": current_doctor_id(),
    })
    patient = patient_service.create(data, request.files.getlist("dicom_file"))
    return jsonify({"patient": PatientSummary.from_db(patient).to_json()}), 201


@patients_bp.post("/<patient_id>/upload-dicom")
def upload_dicom(patient_id):
    result = patient_service.upload_scan(
        patient_id, current_doctor_id(), request.files.getlist("dicom_file")
    )
    return jsonify({"result": result}), 202


@patients_bp.delete("/<patient_id>")
def delete_patient(patient_id):
    patient_service.delete(patient_id, current_doctor_id())
    return "", 204


@patients_bp.post("/<patient_id>/re-segment")
def resegment_patient(patient_id):
    patient = patient_service.resegment(patient_id, current_doctor_id())
    return jsonify({"patient": PatientDetail.from_db(patient).to_json()}), 202


@patients_bp.get("/<patient_id>/download/scan")
def download_scan(patient_id):
    stored = patient_service.get_file(patient_id, current_doctor_id(), SCAN, "Scan file not found")
    return _send_gzip(stored.data, stored.filename or "scan.nii.gz")


@patients_bp.get("/<patient_id>/download/mask")
def download_mask(patient_id):
    stored = patient_service.get_file(
        patient_id, current_doctor_id(), MASK, "Segmentation mask not found"
    )
    return _send_gzip(stored.data, stored.filename or "segmentation_mask.nii.gz")


@patients_bp.get("/<patient_id>/download/both")
def download_both(patient_id):
    buffer, filename = patient_service.build_results_zip(patient_id, current_doctor_id())
    return send_file(buffer, mimetype="application/zip", as_attachment=True, download_name=filename)


def _send_gzip(data: bytes, filename: str):
    return send_file(
        io.BytesIO(data), mimetype="application/gzip",
        as_attachment=True, download_name=filename,
    )
