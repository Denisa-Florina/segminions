class InvalidScanError(Exception):
    """The scan cannot be segmented as uploaded (wrong dimensions, too large, ...)."""


class DicomConversionError(Exception):
    """The uploaded DICOM files cannot be converted to a NIfTI volume."""
