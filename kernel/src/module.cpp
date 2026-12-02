// rso_kernel: the C++ kernel of robot-sys-optimizer v2 (design 6.6).
// Phase 0 spike: proves nanobind + Pinocchio + Coal build and link from the conda env.
#include <nanobind/nanobind.h>
#include <nanobind/stl/array.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

#include <pinocchio/algorithm/frames.hpp>
#include <pinocchio/algorithm/kinematics.hpp>
#include <pinocchio/parsers/urdf.hpp>

#include <coal/collision_object.h>
#include <coal/distance.h>
#include <coal/shape/geometric_shapes.h>

#include <stdexcept>

namespace nb = nanobind;

static std::vector<double> frame_position(const std::string &urdf, const std::string &frame,
                                          const std::vector<double> &q) {
  pinocchio::Model model;
  pinocchio::urdf::buildModel(urdf, model);
  if (static_cast<int>(q.size()) != model.nq) throw std::invalid_argument("q has the wrong size");
  if (!model.existFrame(frame)) throw std::invalid_argument("no frame " + frame);
  pinocchio::Data data(model);
  Eigen::VectorXd qv = Eigen::Map<const Eigen::VectorXd>(q.data(), q.size());
  pinocchio::framesForwardKinematics(model, data, qv);
  const auto &p = data.oMf[model.getFrameId(frame)].translation();
  return {p[0], p[1], p[2]};
}

static coal::Transform3s to_tf(const std::array<double, 16> &T) {
  coal::Matrix3s R;
  coal::Vec3s t;
  for (int i = 0; i < 3; ++i) {
    for (int j = 0; j < 3; ++j) R(i, j) = T[4 * i + j];
    t[i] = T[4 * i + 3];
  }
  return coal::Transform3s(R, t);
}

static double box_distance(const std::array<double, 3> &size_a, const std::array<double, 16> &T_a,
                           const std::array<double, 3> &size_b, const std::array<double, 16> &T_b) {
  coal::Box a(size_a[0], size_a[1], size_a[2]), b(size_b[0], size_b[1], size_b[2]);
  coal::DistanceRequest req;
  req.enable_signed_distance = true;
  coal::DistanceResult res;
  coal::distance(&a, to_tf(T_a), &b, to_tf(T_b), req, res);
  return res.min_distance;
}

NB_MODULE(_core, m) {
  m.doc() = "robot-sys-optimizer v2 C++ kernel";
  m.def("version", []() { return std::string("0.1.0"); });
  m.def("frame_position", &frame_position, nb::arg("urdf"), nb::arg("frame"), nb::arg("q"),
        "World position of a URDF frame at joints q (Pinocchio C++ forward kinematics).");
  m.def("box_distance", &box_distance, nb::arg("size_a"), nb::arg("T_a"), nb::arg("size_b"),
        nb::arg("T_b"),
        "Signed distance between two boxes (full sizes, 4x4 poses row-major) with Coal.");
}
