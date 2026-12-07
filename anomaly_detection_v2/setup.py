from glob import glob

from setuptools import setup

package_name = "anomaly_detection_v2"

setup(
    name=package_name,
    version="0.2.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.py")),
        # Çalışma zamanı varlıkları: ONNX model + kalibrasyon/eşik ayarları + doğrulanmış FMU çözücüsü.
        # Düğüm bunları kurulu share dizininden okur (eğitim dosyalarına bakmaz).
        ("share/" + package_name + "/runtime", ["runtime/residual.onnx", "runtime/runtime_config.json"]),
        ("share/" + package_name + "/runtime/solver", glob("runtime/solver/*.so")),
    ],
    install_requires=["setuptools"],
    zip_safe=False,
    maintainer="Cem Süha Yılmaz",
    maintainer_email="cshyilmaz@gmail.com",
    description="UR10e çevrimiçi anomali tespiti (v2): KTS'siz kalıntı LSTM özkodlayıcı.",
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "detector_v2 = anomaly_detection_v2.detector_node_v2:main",
            "replay_v2 = anomaly_detection_v2.replay_publisher:main",
        ],
    },
)
