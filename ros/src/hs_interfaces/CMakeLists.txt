cmake_minimum_required(VERSION 3.20)
project(hs_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(builtin_interfaces REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/ActuatorCommand.msg"
  "msg/ActuatorState.msg"
  "msg/DriveState.msg"
  "msg/RadarSample.msg"
  "msg/SurfaceSample.msg"
  "msg/Vn300Sample.msg"
  "msg/PlantTruth.msg"
  "msg/PlantRun.msg"
  "msg/SeaTable.msg"
  "msg/PlantSea.msg"
  "msg/ViewLoads.msg"
  "msg/HingeLoads.msg"
  "msg/PartLoads.msg"
  "msg/ViewFlow.msg"
  "msg/PlantVentilation.msg"
  "msg/PlantFailures.msg"
  "msg/SceneFrame.msg"
  "msg/SceneMesh.msg"
  "msg/SceneLattice.msg"
  "msg/SceneControl.msg"
  "msg/SceneRadar.msg"
  "msg/ScenePropeller.msg"
  "msg/SceneDisplay.msg"
  "msg/CraftScene.msg"
  "srv/Step.srv"
  "srv/StartAir.srv"
  "srv/Fail.srv"
  DEPENDENCIES builtin_interfaces)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
