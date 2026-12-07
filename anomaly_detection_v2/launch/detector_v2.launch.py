from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

ARGS = {
    "use_case": "UR10E_INSPECTION",   # HRC | MULTIROBOT_INSPECTION | PICKPLACE | UR10E_INSPECTION
    "quantile": "p99.9",              # eşik persentili: p97 | p99 | p99.9 | p99.99
    "consecutive": "3",               # alarm için ardışık aşım
    "tf_prefix": "ur10e_",
    "joint_states_topic": "/joint_states",
    "log_dir": "",                    # boş = ~/anomali_kayit_v2
}


def generate_launch_description():
    decl = [DeclareLaunchArgument(k, default_value=v) for k, v in ARGS.items()]
    params = {k: LaunchConfiguration(k) for k in ARGS}
    return LaunchDescription(decl + [Node(
        package="anomaly_detection_v2", executable="detector_v2",
        name="anomaly_detector_v2", output="screen", parameters=[params])])
