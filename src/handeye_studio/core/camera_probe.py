"""Read camera profiles without starting streams. Run in an isolated process."""
import json
import sys
from pathlib import Path

import numpy as np

from . import hardware as hw
from .intrinsics import (default_intrinsics_dir, list_saved_intrinsics,
                         match_saved, validate_model)


def _rs_devices():
    rs = hw._import_rs()
    ctx = rs.context()
    for dev in ctx.query_devices():
        serial = hw._device_info(dev, rs, rs.camera_info.serial_number)
        if not serial:
            continue
        profiles = {}
        for sensor in dev.query_sensors():
            for p in sensor.get_stream_profiles():
                if (p.stream_type() != rs.stream.color or p.fps() != 30
                        or p.format() not in (rs.format.bgr8, rs.format.rgb8)):
                    continue
                video = p.as_video_stream_profile()
                size = (video.width(), video.height())
                if isinstance(profiles.get(size), tuple):
                    continue
                profiles.setdefault(size, None)
                try:
                    i = video.get_intrinsics()
                    details = {}
                    dist, warning = hw._rs_distortion(rs, i, details)
                    profiles[size] = warning or (i.fx, i.fy, i.ppx, i.ppy, dist, details)
                except RuntimeError:
                    continue
        if profiles:
            yield hw.CameraDevice(serial, hw._device_info(dev, rs, rs.camera_info.name) or "RealSense",
                                  resolutions=list(profiles)), profiles


def _ob_devices():
    ob = hw._import_orbbec()
    ctx = ob.Context()
    devices = ctx.query_devices()
    for index in range(devices.get_count()):
        dev = devices.get_device_by_index(index)
        info = dev.get_device_info()
        serial = str(info.get_serial_number() or info.get_uid() or "")
        if not serial:
            continue
        pipeline = ob.Pipeline(dev)
        group = pipeline.get_stream_profile_list(ob.OBSensorType.COLOR_SENSOR)
        sizes = set()
        for j in range(group.get_count()):
            p = group.get_stream_profile_by_index(j)
            sizes.add((p.get_width(), p.get_height()))
        profiles = {}
        for size in sizes:
            try:
                p = hw.OrbbecCamera._pick_profile(ob, group, *size, 30)
                i = p.get_intrinsic()
                if (p.get_width(), p.get_height()) != size:
                    continue
                details = {}
                dist, warning = hw._ob_distortion(p, i, info.get_name(), details)
                profiles[size] = warning or (i.fx, i.fy, i.cx, i.cy, dist, details)
            except (RuntimeError, AttributeError):
                continue
        if sizes:
            yield hw.CameraDevice(serial, info.get_name(), backend="orbbec",
                                  resolutions=sorted(sizes)), profiles


def describe(device, profiles, records):
    ident = device.identifier()
    result = dict(backend=device.backend, name=device.name, path=ident, sizes=[])
    for size in sorted(set(device.resolutions), reverse=True):
        item = dict(width=size[0], height=size[1], source="")
        record = match_saved(records, device.backend, ident, size, live_name=device.name)
        if record:
            item.update(source="saved", K=record.K.tolist(), dist=record.dist.tolist(),
                        rms=record.rms_px, file=str(record.path))
            if record.payload.get("source") == "realsense_factory_sdk_deprojection_fit":
                check = record.payload.get("conversion_check")
                maximum = check.get("max_px") if isinstance(check, dict) else None
                item["adaptation"] = dict(original=record.payload.get("factory_model"),
                                          status="本地保存的出厂转换结果")
                if isinstance(maximum, (int, float)) and 0 <= maximum < float("inf"):
                    item["adaptation"]["max_px"] = maximum
        elif isinstance(profiles.get(size), str):
            item["warning"] = profiles[size]
        elif profiles.get(size):
            fx, fy, cx, cy, dist, *metadata = profiles[size]
            K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]], dtype=float)
            try:
                validate_model(K, dist, *size)
            except ValueError:
                pass
            else:
                item.update(source="factory", K=K.tolist(), dist=dist.tolist(),
                            adaptation=metadata[0] if metadata else {})
        result["sizes"].append(item)
    return result


def scan(root):
    records = list_saved_intrinsics(default_intrinsics_dir(root))
    cameras = []
    errors = []
    vendors = set()
    for path in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        try:
            vendors.add(path.read_text().strip())
        except OSError:
            pass
    for backend, reader, vendor in (("RealSense", _rs_devices, "8086"),
                                    ("Orbbec", _ob_devices, "2bc5")):
        if vendors and vendor not in vendors:
            continue
        try:
            for device, profiles in reader():
                cameras.append(describe(device, profiles, records))
        except Exception as exc:
            errors.append(f"{backend}: {exc}")
    for device in hw.list_uvc_cameras():
        if any(c["backend"] in device.name.lower() for c in cameras if c["backend"] != "uvc"):
            continue
        if device.resolutions:
            cameras.append(describe(device, {}, records))
    return dict(cameras=cameras, errors=errors)


if __name__ == "__main__":
    print("HAND_EYE_PROBE=" + json.dumps(scan(Path(sys.argv[1])), allow_nan=False), flush=True)
