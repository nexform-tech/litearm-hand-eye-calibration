from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from handeye_studio.core.boards import (
    BoardSpec,
    detect_board,
    detect_board_points,
    render_board_image,
)
from handeye_studio.core.calibration import solve_all
from handeye_studio.core.capture import CaptureSession
from handeye_studio.core.dataset import (
    MODE_EYE_IN_HAND,
    MODE_EYE_TO_HAND,
    load_dataset,
    parse_intrinsics,
)
from handeye_studio.core.demo import generate_demo_dataset
from handeye_studio.core.export import build_result_payload, write_result
from handeye_studio.core.hardware import CameraIntrinsics
from handeye_studio.core.intrinsics import (
    build_intrinsics_payload,
    calibrate_camera_intrinsics,
    camera_identity_matches,
    default_intrinsics_dir,
    list_saved_intrinsics,
    load_saved_intrinsics,
    save_intrinsics_payload,
    write_intrinsics_json,
)
from handeye_studio.core.geometry import (
    R_to_rpy,
    inv_T,
    make_T,
    rpy_to_R,
    transform_error,
)
from handeye_studio.state import AppState


def _random_T(rng: np.random.Generator, span: float = 0.3) -> np.ndarray:
    A = rng.normal(size=(3, 3))
    Q, R = np.linalg.qr(A)
    Q = Q @ np.diag(np.sign(np.diag(R)))
    if np.linalg.det(Q) < 0:
        Q[:, 0] *= -1
    return make_T(Q, rng.uniform(-span, span, 3))


def test_transform_roundtrip() -> None:
    rng = np.random.default_rng(4)
    T = _random_T(rng)
    assert np.allclose(inv_T(T) @ T, np.eye(4), atol=1e-10)
    rpy = R_to_rpy(T[:3, :3])
    assert np.allclose(rpy_to_R(rpy), T[:3, :3], atol=1e-10)


@pytest.mark.parametrize("mode", [MODE_EYE_IN_HAND, MODE_EYE_TO_HAND])
def test_handeye_solver_conventions(mode: str) -> None:
    rng = np.random.default_rng(9)
    X_true = _random_T(rng)
    Z_true = _random_T(rng)
    poses = []
    observations = []
    for _ in range(12):
        P = _random_T(rng)
        if mode == MODE_EYE_IN_HAND:
            B = inv_T(P @ X_true) @ Z_true
        else:
            B = inv_T(Z_true) @ P @ X_true
        poses.append(P)
        observations.append(B)
    run = solve_all(poses, observations, mode)
    assert run.best.median_mm < 1e-6
    assert run.best.median_deg < 1e-5
    assert transform_error(run.best.X, X_true)[1] < 1e-6
    assert transform_error(run.best.Z, Z_true)[1] < 1e-6


@pytest.mark.parametrize("mode", [MODE_EYE_IN_HAND, MODE_EYE_TO_HAND])
def test_demo_end_to_end(tmp_path: Path, mode: str) -> None:
    folder = generate_demo_dataset(tmp_path / mode, mode, poses=10, seed=31)
    dataset = load_dataset(folder)
    assert dataset.mode == mode
    observations = []
    poses = []
    for sample in dataset.samples:
        image = cv2.imread(str(sample.image_path))
        assert image is not None
        obs = detect_board(image, dataset.board, dataset.K, dataset.dist)
        assert obs is not None
        assert obs.reproj_px < 2.0
        observations.append(obs.T_cam_board)
        poses.append(sample.T_base_flange)
    run = solve_all(poses, observations, mode)
    assert run.best.median_mm < 2.5
    assert run.best.median_deg < 0.15

    ground_truth = json.load(open(folder / "capture.json", encoding="utf-8"))[
        "ground_truth"
    ]
    if mode == MODE_EYE_IN_HAND:
        X_true = np.asarray(ground_truth["T_flange_cam"])
        Z_true = np.asarray(ground_truth["T_base_board"])
    else:
        X_true = np.asarray(ground_truth["T_flange_board"])
        Z_true = np.asarray(ground_truth["T_base_cam"])
    assert transform_error(run.best.X, X_true)[1] < 8.0
    assert transform_error(run.best.Z, Z_true)[1] < 8.0


def test_csv_loader_units_and_export(tmp_path: Path) -> None:
    demo_folder = generate_demo_dataset(
        tmp_path / "demo", MODE_EYE_IN_HAND, poses=8, seed=13
    )
    capture = json.load(open(demo_folder / "capture.json", encoding="utf-8"))
    data_folder = tmp_path / "csv_data"
    data_folder.mkdir()
    for entry in capture["captures"]:
        src = demo_folder / entry["image"]
        (data_folder / entry["image"]).write_bytes(src.read_bytes())

    with open(data_folder / "poses.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["image", "x_mm", "y_mm", "z_mm", "rx_deg", "ry_deg", "rz_deg"])
        for entry in capture["captures"]:
            T = np.asarray(entry["T_base_flange"], dtype=float)
            rpy = np.rad2deg(R_to_rpy(T[:3, :3]))
            writer.writerow([entry["image"], *(T[:3, 3] * 1000.0), *rpy])

    dataset = load_dataset(data_folder, fallback_mode=MODE_EYE_IN_HAND)
    assert dataset.mode == MODE_EYE_IN_HAND
    assert len(dataset.samples) == 8
    expected = np.asarray(capture["captures"][0]["T_base_flange"], dtype=float)
    actual = dataset.samples[0].T_base_flange
    assert np.allclose(actual, expected, atol=1e-8)

    # Use the demo manifest to supply board/intrinsics for a complete solve.
    demo_dataset = load_dataset(demo_folder)
    state = AppState(
        mode=demo_dataset.mode,
        dataset=demo_dataset,
        board=demo_dataset.board,
        K=demo_dataset.K,
        dist=demo_dataset.dist,
    )
    observations = []
    poses = []
    for sample in demo_dataset.samples:
        image = cv2.imread(str(sample.image_path))
        obs = detect_board(image, demo_dataset.board, demo_dataset.K, demo_dataset.dist)
        observations.append(obs)
        poses.append(sample.T_base_flange)
    state.observations = observations
    state.detections_done = True
    used_poses, used_obs, _indices = state.included_poses_and_observations()
    state.run = solve_all(used_poses, used_obs, state.mode)
    state.selected_method = state.run.best_method
    payload = build_result_payload(state, state.run.best)
    assert payload["mode"] == MODE_EYE_IN_HAND
    assert "T_flange_cam" in payload["transforms"]
    assert len(payload["poses"]) == 8

    out_json = write_result(tmp_path / "result.json", payload)
    out_yaml = write_result(tmp_path / "result.yaml", payload)
    assert out_json.stat().st_size > 1000
    assert out_yaml.stat().st_size > 1000
    assert json.load(open(out_json, encoding="utf-8"))["schema"] == 1


@pytest.mark.parametrize("bad", [
    {"dictionary": "unknown"}, {"board_type": "other"}, {"square_size_mm": 29},
    {"legacy_pattern": True}, {"squares_y": 6}, {"layout": [[0]]},
])
def test_reject_other_boards(bad):
    with pytest.raises(ValueError, match="不兼容"):
        BoardSpec.from_dict(bad)


def test_board_generation_and_detection() -> None:
    spec = BoardSpec.from_dict(BoardSpec().to_dict())
    K = np.array([[900.0, 0.0, 480.0], [0.0, 900.0, 360.0], [0.0, 0.0, 1.0]])
    dist = np.zeros(5)
    image = render_board_image(spec, dpi=220, margin_mm=10, max_size_px=500)
    canvas = np.full((720, 960, 3), 120, dtype=np.uint8)
    x = (960 - image.shape[1]) // 2
    y = (720 - image.shape[0]) // 2
    canvas[y : y + image.shape[0], x : x + image.shape[1]] = image
    obs = detect_board(canvas, spec, K, dist, min_corners=4)
    assert obs is not None
    assert obs.reproj_px < 2.0


def test_capture_session_roundtrip(tmp_path: Path) -> None:
    demo_folder = generate_demo_dataset(
        tmp_path / "demo_capture", MODE_EYE_IN_HAND, poses=6, seed=23
    )
    demo = load_dataset(demo_folder)
    camera = CameraIntrinsics(
        serial="TEST",
        name="Test Camera",
        width=demo.width,
        height=demo.height,
        fps=30,
        fx=float(demo.K[0, 0]),
        fy=float(demo.K[1, 1]),
        cx=float(demo.K[0, 2]),
        cy=float(demo.K[1, 2]),
        model="none",
        coeffs=[],
        K=demo.K.copy(),
        dist=demo.dist.copy(),
    )
    session = CaptureSession(
        tmp_path / "live_capture", MODE_EYE_IN_HAND, demo.board, camera
    )
    for sample in demo.samples[:4]:
        image = cv2.imread(str(sample.image_path))
        obs = detect_board(image, demo.board, demo.K, demo.dist)
        assert obs is not None
        rpy = R_to_rpy(sample.T_base_flange[:3, :3])
        tcp = [*sample.T_base_flange[:3, 3], *rpy]
        session.add(image, tcp, sample.T_base_flange, obs)
    assert session.count == 4
    session.undo_last()
    assert session.count == 3
    manifest = session.finalize()
    assert manifest.is_file()

    reloaded = load_dataset(session.folder)
    assert reloaded.mode == MODE_EYE_IN_HAND
    assert len(reloaded.samples) == 3
    assert reloaded.K is not None and np.allclose(reloaded.K, demo.K)
    assert np.allclose(
        reloaded.samples[0].T_base_flange,
        demo.samples[0].T_base_flange,
        atol=1e-9,
    )


def test_camera_intrinsic_calibration(tmp_path: Path) -> None:
    demo_folder = generate_demo_dataset(
        tmp_path / "demo_intrinsics", MODE_EYE_IN_HAND, poses=12, seed=41
    )
    demo = load_dataset(demo_folder)
    views = []
    for sample in demo.samples:
        image = cv2.imread(str(sample.image_path))
        corr = detect_board_points(image, demo.board, min_corners=8)
        assert corr is not None
        views.append(corr)
    result = calibrate_camera_intrinsics(
        views, (demo.width, demo.height), fix_k3=True
    )
    assert result.n_views == 12
    assert result.rms_px < 0.8
    assert abs(result.K[0, 0] - demo.K[0, 0]) / demo.K[0, 0] < 0.05
    assert abs(result.K[1, 1] - demo.K[1, 1]) / demo.K[1, 1] < 0.05
    assert abs(result.K[0, 2] - demo.K[0, 2]) < 10
    assert abs(result.K[1, 2] - demo.K[1, 2]) < 10
    payload = build_intrinsics_payload(
        result, camera_name="Test", camera_path="/dev/video0", board=demo.board
    )
    assert payload["width"] == demo.width
    assert payload["height"] == demo.height
    assert len(payload["distortion_coefficients"]) == 5
    assert abs(result.dist[4]) < 1e-12
    out = write_intrinsics_json(tmp_path / "intrinsics.json", payload)
    assert out.is_file()

    # The file written by this app must be readable by its own parser/loader.
    K2, dist2, width2, height2 = parse_intrinsics(payload)
    assert K2 is not None and dist2 is not None
    assert np.allclose(K2, payload["intrinsic_matrix"])
    assert np.allclose(dist2, payload["distortion_coefficients"])
    assert (width2, height2) == (demo.width, demo.height)
    saved = load_saved_intrinsics(out)
    assert np.allclose(saved.K, result.K)
    assert saved.width == demo.width and saved.height == demo.height
    assert saved.camera_name == "Test"
    assert saved.camera_path == "/dev/video0"


def test_saved_intrinsics_library(tmp_path: Path) -> None:
    K = np.array([[610.0, 0.0, 320.0], [0.0, 608.0, 240.0], [0.0, 0.0, 1.0]])
    dist = [-0.02, 0.01, 0.001, -0.002, 0.0]
    for name, video, width, height, created in (
        ("Cam A", "/dev/video0", 640, 480, "2026-11-09T10:00:00+08:00"),
        ("Cam B", "/dev/video2", 1280, 720, "2026-11-10T09:09:01+08:00"),
    ):
        payload = {
            "schema": 1,
            "created_at": created,
            "camera": {
                "name": name,
                "path": video,
                "backend": "uvc",
                "width": width,
                "height": height,
            },
            "width": width,
            "height": height,
            "intrinsic_matrix": K.tolist(),
            "distortion_coefficients": dist,
            "reprojection_rms_px": 0.25,
            "views": 12,
        }
        save_intrinsics_payload(
            tmp_path,
            payload,
            camera_name=name,
            width=width,
            height=height,
        )

    folder = default_intrinsics_dir(tmp_path)
    assert folder.is_dir()
    (folder / "broken.json").write_text("{not json", encoding="utf-8")
    # A hand-eye result embeds a camera matrix, but must never be listed as a
    # saved intrinsic: it has no camera identity and gets auto-applied.
    (folder / "handeye_result.json").write_text(
        json.dumps(
            {
                "application": "HandEye Studio",
                "source": {"dataset": "/tmp/eye_to_hand"},
                "camera": {
                    "width": 1280,
                    "height": 720,
                    "intrinsic_matrix": K.tolist(),
                    "distortion_coefficients": dist,
                },
                "transforms": {"T_base_cam": {}},
                "poses": [],
            }
        ),
        encoding="utf-8",
    )

    records = list_saved_intrinsics(folder)
    assert [record.camera_name for record in records] == ["Cam B", "Cam A"]
    newest = records[0]
    assert (newest.width, newest.height) == (1280, 720)
    assert newest.camera_path == "/dev/video2"
    assert newest.backend == "uvc"
    assert newest.rms_px == pytest.approx(0.25)
    assert "Cam B" in newest.label and "1280×720" in newest.label
    assert newest.camera_meta()["path"] == "/dev/video2"


def test_saved_intrinsics_rejects_handeye_result(tmp_path: Path) -> None:
    K = np.array([[900.0, 0.0, 640.0], [0.0, 900.0, 360.0], [0.0, 0.0, 1.0]])
    path = write_intrinsics_json(
        tmp_path / "handeye_result.json",
        {
            "application": "HandEye Studio",
            "source": {"dataset": "/tmp/capture"},
            "camera": {
                "width": 1280,
                "height": 720,
                "intrinsic_matrix": K.tolist(),
                "distortion_coefficients": [0, 0, 0, 0, 0],
            },
            "transforms": {"T_base_cam": {}},
            "poses": [],
        },
    )
    with pytest.raises(ValueError):
        load_saved_intrinsics(path)


def test_saved_intrinsics_accepts_legacy_identity_file(tmp_path: Path) -> None:
    K = np.array([[700.0, 0.0, 320.0], [0.0, 700.0, 240.0], [0.0, 0.0, 1.0]])
    path = write_intrinsics_json(
        tmp_path / "legacy.json",
        {
            "camera": {
                "name": "Legacy UVC",
                "path": "/dev/video4",
                "backend": "uvc",
                "width": 640,
                "height": 480,
            },
            "intrinsic_matrix": K.tolist(),
            "distortion_coefficients": [0, 0, 0, 0, 0],
        },
    )
    record = load_saved_intrinsics(path)
    assert record.camera_path == "/dev/video4"
    assert record.camera_name == "Legacy UVC"
    assert record.backend == "uvc"


def test_saved_intrinsics_rejects_name_only_file(tmp_path: Path) -> None:
    K = np.array([[700.0, 0.0, 320.0], [0.0, 700.0, 240.0], [0.0, 0.0, 1.0]])
    path = write_intrinsics_json(
        tmp_path / "name_only.json",
        {
            "camera": {"name": "My Camera", "backend": "uvc"},
            "width": 640,
            "height": 480,
            "intrinsic_matrix": K.tolist(),
            "distortion_coefficients": [0, 0, 0, 0, 0],
        },
    )
    with pytest.raises(ValueError):
        load_saved_intrinsics(path)


def test_camera_identity_matching() -> None:
    meta = {"path": "TEST-CAMERA-01", "backend": "realsense"}
    assert camera_identity_matches(meta, "realsense", "TEST-CAMERA-01")
    assert not camera_identity_matches(meta, "realsense", "TEST-CAMERA-02")
    assert not camera_identity_matches(meta, "uvc", "TEST-CAMERA-01")
    assert not camera_identity_matches({}, "realsense", "TEST-CAMERA-01")
    assert not camera_identity_matches(None, "realsense", "TEST-CAMERA-01")
    # A UVC path identity behaves the same way.
    uvc = {"path": "/dev/video8", "backend": "uvc"}
    assert camera_identity_matches(uvc, "uvc", "/dev/video8")
    assert not camera_identity_matches(uvc, "uvc", "/dev/video0")


@pytest.fixture
def pdf_board(tmp_path, monkeypatch):
    """Exercise the shipped PDF instead of OpenCV's synthetic board generator."""
    import shutil
    import subprocess
    from handeye_studio.core import demo

    renderer = shutil.which("pdftoppm")
    if not renderer:
        pytest.skip("PDF integration tests require pdftoppm")
    subprocess.run([renderer, "-r", "254", "-singlefile", "-png",
                    str(ROOT / "docs/ChArUco_A4_7x5.pdf"), str(tmp_path / "page")],
                   check=True)
    page = cv2.imread(str(tmp_path / "page.png"))
    # 10 px/mm. Exclude header and footer, keep a 10 mm white margin.
    crop = page[200:1900, 335:2635]
    assert cv2.boundingRect((crop[:, :, 0] < 128).astype(np.uint8)) == (100, 100, 2100, 1500)
    corr = detect_board_points(page, BoardSpec())
    assert corr is not None and corr.n_corners == 24

    def render(spec, *, dpi, margin_mm):
        assert margin_mm == 10
        return cv2.resize(crop, None, fx=dpi / 254, fy=dpi / 254)

    monkeypatch.setattr(demo, "render_board_image", render)


@pytest.mark.parametrize("mode", [MODE_EYE_IN_HAND, MODE_EYE_TO_HAND])
def test_pdf_handeye(tmp_path, pdf_board, mode):
    test_demo_end_to_end(tmp_path, mode)


def test_pdf_intrinsics(tmp_path, pdf_board):
    test_camera_intrinsic_calibration(tmp_path)


def test_reject_wrong_board_on_load(tmp_path):
    (tmp_path / "capture.json").write_text(json.dumps({"board": {"marker_size_mm": 20}}))
    with pytest.raises(ValueError, match="不兼容"):
        load_dataset(tmp_path)


@pytest.mark.parametrize("width, count", [(5, 16), (7, 24)])
def test_auto_layout(width, count):
    spec = BoardSpec(width)
    image = render_board_image(spec, max_size_px=640)
    corr = detect_board_points(image)
    assert corr.board == spec and corr.n_corners == count
    assert detect_board_points(image, BoardSpec(12-width)) is None
    assert BoardSpec.from_dict(spec.to_dict()) == spec
    partial = image[:, :int(image.shape[1] * .78)]
    assert detect_board_points(partial).board == spec


@pytest.mark.parametrize("mode", [MODE_EYE_IN_HAND, MODE_EYE_TO_HAND])
def test_import_5x5_and_solve(tmp_path, mode, monkeypatch):
    from handeye_studio.core import demo
    assert demo.DEMO_BOARD == BoardSpec(7)
    monkeypatch.setattr(demo, "DEMO_BOARD", BoardSpec(5))
    folder = generate_demo_dataset(tmp_path / mode, mode, poses=10, seed=31)
    dataset = load_dataset(folder)
    assert dataset.board == BoardSpec(5)
    manifest = folder / "capture.json"
    doc = json.loads(manifest.read_text())
    del doc["board"]
    manifest.write_text(json.dumps(doc))
    dataset = load_dataset(folder)
    assert dataset.board == BoardSpec(5)
    poses, observations = [], []
    for sample in dataset.samples:
        obs = detect_board(cv2.imread(str(sample.image_path)), None, dataset.K, dataset.dist)
        assert obs.board == dataset.board and obs.n_corners <= 16
        poses.append(sample.T_base_flange)
        observations.append(obs.T_cam_board)
    assert solve_all(poses, observations, mode).best.median_mm < 2.5


@pytest.mark.parametrize("length", [0.022, 0.0225])
def test_legacy_inner_corners(length):
    spec = BoardSpec.from_dict(dict(squares_x=6, squares_y=6, dictionary="DICT_4X4_50",
                                    legacy_pattern=True, marker_length_m=length))
    assert spec.corner_count == 25 and spec.marker_length_m == length
    assert BoardSpec.from_dict(spec.to_dict()) == spec
    image = render_board_image(spec, max_size_px=650)
    assert detect_board_points(image).n_corners == 25
    assert detect_board_points(image, spec).board == spec
    assert detect_board_points(image, BoardSpec(5)) is None


def test_rs_inverse_factory_fit():
    rs = pytest.importorskip("pyrealsense2")
    from handeye_studio.core.hardware import _rs_distortion
    i = rs.intrinsics()
    i.width, i.height = 1280, 720
    i.fx, i.fy, i.ppx, i.ppy = 657., 655., 629., 361.
    i.model = rs.distortion.inverse_brown_conrady
    i.coeffs = [-0.05, 0.06, -0.00035, -0.00013, -0.021]
    dist, warning = _rs_distortion(rs, i)
    assert warning is None and np.linalg.norm(dist) > 0
    uv = np.random.default_rng(7).uniform([0, 0], [1279, 719], size=(500, 2))
    rays = np.array([rs.rs2_deproject_pixel_to_point(i, pt, 1.) for pt in uv.tolist()])
    K = np.array([[i.fx, 0., i.ppx], [0., i.fy, i.ppy], [0., 0., 1.]])
    projected = cv2.projectPoints(rays, np.zeros(3), np.zeros(3), K, dist)[0]
    assert np.linalg.norm(projected.reshape(-1, 2) - uv, axis=1).max() < .01


def test_rs_reject_bad_fit_and_keep_standard():
    from types import SimpleNamespace
    from handeye_studio.core.hardware import _rs_distortion
    rs = SimpleNamespace(distortion=SimpleNamespace(),
                         rs2_deproject_pixel_to_point=lambda i, pt, z: [0., 0., 1.])
    i = SimpleNamespace(width=640, height=480, fx=440., fy=440., ppx=320., ppy=240.,
                        model="inverse_brown_conrady", coeffs=[.1, .1, 0., 0., 0.])
    assert _rs_distortion(rs, i)[1]
    i.model = "brown_conrady"
    dist, warning = _rs_distortion(rs, i)
    assert warning is None and np.allclose(dist, i.coeffs)
    i.model = "ftheta"
    assert _rs_distortion(rs, i)[1]


def test_modified_brown_realsense_projection():
    rs = pytest.importorskip("pyrealsense2")
    from handeye_studio.core.hardware import _rs_distortion
    intr = rs.intrinsics()
    intr.width, intr.height = 1280, 720
    intr.fx, intr.fy, intr.ppx, intr.ppy = 800., 802., 641., 355.
    intr.model = rs.distortion.modified_brown_conrady
    intr.coeffs = [-.06, .02, .0002, -.0001, -.004]
    details = {}
    dist, warning = _rs_distortion(rs, intr, details)
    assert warning is None and details['max_px'] < .1
    rays = np.array([[.52, .25, 1.], [-.63, .36, 1.], [.31, -.23, 1.]])
    ref = [rs.rs2_project_point_to_pixel(intr, pt) for pt in rays.tolist()]
    K = np.array([[800., 0, 641], [0, 802., 355], [0, 0, 1.]])
    projected = cv2.projectPoints(rays, np.zeros(3), np.zeros(3), K, dist)[0]
    assert np.linalg.norm(projected.reshape(-1, 2) - ref, axis=1).max() < .1
    intr.model = rs.distortion.kannala_brandt4
    intr.coeffs = [0.] * 5
    assert _rs_distortion(rs, intr)[1]


@pytest.mark.parametrize("model,n", [("BROWN_CONRADY", 5), ("BROWN_CONRADY_K6", 8),
                                     ("MODIFIED_BROWN_CONRADY", 5), ("INVERSE_BROWN_CONRADY", 5)])
def test_ob_models(model, n):
    from types import SimpleNamespace
    from handeye_studio.core.hardware import _ob_distortion
    i = SimpleNamespace(width=640, height=480, fx=520., fy=525., cx=321., cy=241.)
    d = SimpleNamespace(model=model, k1=-.018, k2=.005, k3=.0001, k4=.01 if n == 8 else 0.,
                        k5=0., k6=0., p1=.0001, p2=-.0003)
    p = SimpleNamespace(get_width=lambda:640, get_height=lambda:480, get_distortion=lambda:d)
    details = {}
    dist, warning = _ob_distortion(p, i, "Orbbec", details)
    assert not warning and dist.size == n and np.any(dist)
    if model.startswith("BROWN"):
        assert np.allclose(dist, [d.k1,d.k2,d.p1,d.p2,d.k3,d.k4,d.k5,d.k6][:n])
        assert details["roundtrip_px"] < .1
    else:
        assert details["max_px"] < .1
    assert not _ob_distortion(p, i, "Orbbec Gemini 305", {})[0].any()
    d.model = "KANNALA_BRANDT4"
    assert _ob_distortion(p, i, "Orbbec", {})[1]
    d.model = "NONE"
    assert not _ob_distortion(p, i, "Orbbec", {})[0].any()
