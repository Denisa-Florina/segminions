# `app/ml/` – pipeline-ul de segmentare

Folderul ăsta transformă fișierele DICOM încărcate de doctor într-un volum 3D și rulează
modelul nnU-Net pe el. Nu știe nimic despre Flask, HTTP sau Firestore: primește bytes,
returnează bytes și metrici. Legătura cu restul aplicației o face
`services/patient_service.py`.

## Fișierele, pe scurt

| Fișier | Ce face |
|---|---|
| `dicom_converter.py` | DICOM (multe felii `.dcm`) → un singur volum NIfTI (`.nii.gz`) |
| `nifti_io.py` | citește / scrie `.nii.gz` în memorie (`BytesIO`) |
| `inference.py` | clasa `Segmenter`: rulează modelul pe un volum NIfTI |
| `model_loader.py` | încarcă rețeaua nnU-Net și fișierele ei de configurare |
| `preprocessing.py` | normalizarea intensităților și redimensionarea feliilor |
| `sliding_window.py` | rulează modelul pe bucăți (patch-uri) dintr-o felie și le combină |
| `metrics.py` | voxeli segmentați, volum în mm³, încredere |
| `simulation.py` | mască falsă când modelul lipsește (doar dev / teste) |
| `errors.py` | `DicomConversionError`, `InvalidScanError` |

## Imaginea de ansamblu

```
                         patient_service.py
                ┌──────────────┼─────────────────────┐
                │ la upload    │ la upload           │ în coada de joburi
                ▼              ▼                     ▼
   convert_dicom_series   Segmenter.check_scan   Segmenter.segment
      (dicom_converter)        (inference)          (inference)
                │              │                     │
                ▼              ▼                     ▼
          NiftiScan       eroare dacă e        (metrici, mască .nii.gz)
      (.nii.gz + nume)    prea mare (400)
```

1. **Upload:** fișierele `.dcm` sunt convertite în `.nii.gz`, apoi `check_scan` verifică
   imediat dacă scanul nu e prea mare. Dacă e, doctorul primește eroarea pe loc.
2. **Coada de joburi:** în fundal, `segment` rulează modelul și întoarce masca și metricile.

## 1. Conversia DICOM → NIfTI (`dicom_converter.py`)

```
convert_dicom_series(files)
 │
 ├─ _read_slices(files)
 │    ├─ ignoră fișierele care nu sunt .dcm
 │    ├─ pydicom.dcmread(...)          citește fiecare felie
 │    └─ sortează feliile după z       (ImagePositionPatient[2], picioare → cap)
 │
 ├─ _stack_slices(slices)
 │    ├─ _to_hounsfield(slice)         valori stocate → HU (RescaleSlope/Intercept)
 │    ├─ .T                            (rânduri, coloane) = (y, x)  →  (x, y)
 │    └─ np.stack(axis=-1)             felii 2D → volum 3D (x, y, z)
 │
 ├─ _build_affine(slices)              mărimea unui voxel în mm, pe diagonală
 │    └─ _slice_spacing(slices)        distanța dintre felii (z)
 │
 └─ write_nifti(volume, affine)        (nifti_io) → .nii.gz în memorie
      │
      ▼
   NiftiScan(stream, filename, size)
```

Orice eroare de citire devine `DicomConversionError`, pe care serviciul o transformă
într-un răspuns 400 cu un mesaj clar.

## 2. Încărcarea modelului (`model_loader.py`)

Se face **o singură dată**, la pornirea aplicației (`extensions.init_segmenter`).

```
Segmenter.__init__
 └─ load_nnunet_model(model_dir)
      ├─ citește plans.json      (patch_size, spacing, statistici de intensitate)
      ├─ citește dataset.json    (etichetele: background, structura)
      ├─ _build_network(...)     construiește rețeaua 2D (PlainConvUNet)
      └─ _load_checkpoint(...)   încarcă greutățile din checkpoint_final.pth
      │
      ▼
   NnUnetModel  (sau None dacă lipsesc fișierele / nu se potrivesc)
```

Dacă rezultatul e `None`:
- **producție:** aplicația **refuză să pornească**;
- **dev / teste:** `segment` folosește `simulation.py` (mască falsă, marcată `simulated`).

## 3. Segmentarea (`inference.py`)

```
Segmenter.segment(nifti_stream)
 └─ _run_model
      │
      ├─ _plan
      │    ├─ read_nifti                   (nifti_io)
      │    ├─ get_fdata, get_zooms         volum (x, y, z) + mărimea voxelului
      │    ├─ resampled_shape              (preprocessing) mărimea feliei la 0.4 mm
      │    └─ _check_size
      │         └─ count_patches           (sliding_window) prea multe treceri? → InvalidScanError
      │
      ├─ normalize_ct                      (preprocessing) taie la percentile + z-score
      │
      ├─ pentru fiecare felie k:
      │    ├─ .T + resize_2d               (preprocessing) → (y, x) la 0.4 mm
      │    ├─ predict_sliding_window       (sliding_window)
      │    │    ├─ compute_steps           pozițiile ferestrelor (50% suprapunere)
      │    │    ├─ gaussian_importance_map centrul patch-ului contează mai mult
      │    │    └─ _predict_patches        rețeaua PyTorch (+ mirroring, dacă e pornit)
      │    ├─ resize_2d                    înapoi la mărimea originală
      │    └─ _foreground_probability      logits → probabilitate 0–1
      │
      ├─ probability > 0.5  →  mască
      ├─ calculate_metrics                 (metrics) voxeli, mm³, încredere
      └─ write_nifti(mask, affine)         (nifti_io) aceeași affine ca scanul
      │
      ▼
   (metrics, mask .nii.gz)
```

`check_scan` rulează doar partea de `_plan`, ca să respingă scanurile prea mari
înainte să intre în coadă.

## Cine pe cine apelează

```
dicom_converter ──► nifti_io ◄── inference ◄── (patient_service)
                        ▲           │
                        │           ├──► model_loader
                   simulation ◄─────┤
                                    ├──► preprocessing
                                    ├──► sliding_window
                                    ├──► metrics
                                    └──► errors ◄── dicom_converter
```

`errors.py` nu importă nimic greu (nici PyTorch), ca serviciul să poată prinde excepțiile
fără să încarce modelul.

## Formele array-urilor pe parcurs

Exemplu: un crop CBCT de 58 × 55 × 119 voxeli, la 0.4 mm.

| Pas | Formă | Ce conține |
|---|---|---|
| `pixel_array` (o felie DICOM) | `(55, 58)` = (y, x) | valori stocate |
| după `_to_hounsfield` + `.T` | `(58, 55)` = (x, y) | HU |
| `volume` după `np.stack` | `(58, 55, 119)` = (x, y, z) | HU |
| `normalized[:, :, k].T` | `(55, 58)` = (y, x) | valori normalizate |
| `logits` pentru o felie | `(2, 55, 58)` | scor fundal / structură |
| `probability` | `(58, 55, 119)` | 0–1 per voxel |
| `mask` | `(58, 55, 119)` | 0 sau 1 per voxel |

## Limitări cunoscute

- Modelul e **2D**: rulează felie cu felie. Checkpoint-ul din `ml_weights/nnunet_127`
  e antrenat **3d_fullres** și nu se poate încărca fără inferență 3D.
- Modelul a fost antrenat pe **crop-uri mici** (~2–5 cm), nu pe CBCT-uri întregi; un
  scan întreg depășește limita `MAX_INFERENCE_PATCHES`.
- Feliile se sortează după z, ceea ce e corect doar pentru scanuri **axiale**.
- Affine-ul conține doar mărimea voxelului, fără orientare și origine.
- Fișierele DICOM **multi-frame** nu sunt suportate.
