#ifdef IPPL_ENABLE_CATALYST
#include "Algorithms/SteeringParameter.h"

#include <cmath>
#include <format>
#include <memory>
#include <vector>
#include "AbsBeamline/FieldmapElement.h"
#include "AbsBeamline/Multipole.h"
#include "AbsBeamline/RBend.h"
#include "AbsBeamline/RFCavity.h"
#include "AbsBeamline/SBend.h"
#include "AbsBeamline/Solenoid.h"
#include "Utilities/OpalException.h"

namespace {
    using opalx::SteeringParameter;

    void requireRigidity(double factor, const std::string& target) {
        if (!std::isfinite(factor) || factor == 0)
            throw OpalException(
                    "CATALYST", target + " requires finite nonzero reference momentum.");
    }

    template <class Bend>
    SteeringParameter bendParameter(
            Bend& bend, const std::string& attribute, const std::string& target, double factor) {
        if (attribute != "K0" && attribute != "K0S" && attribute != "K1" && attribute != "K1S")
            throw OpalException(
                    "CATALYST", target + " expects K0, K0S, K1 or K1S on an analytic bend.");
        requireRigidity(factor, target);
        const size_t order   = attribute[1] - '0';
        const bool skew      = attribute.ends_with('S');
        const auto values    = bend.getFieldComponents(skew);
        const double initial = order < values.size() ? values[order] / factor : 0.0;
        auto assign          = [&bend, order, skew, factor](double value) {
            // Bend clones initially share Kokkos views. setFieldComponents allocates private
            // views. Read both current arrays so independent edits compose in either order.
            const auto n = bend.getFieldComponents(false);
            const auto s = bend.getFieldComponents(true);
            std::vector<double> normal(n.begin(), n.end()), skewed(s.begin(), s.end());
            auto& coefficients = skew ? skewed : normal;
            if (coefficients.size() <= order) coefficients.resize(order + 1);
            coefficients[order] = value * factor;
            bend.setFieldComponents(normal, skewed);
        };
        return {initial, order == 0 ? "m^-1" : "m^-2", assign, factor};
    }

    SteeringParameter multipoleParameter(
            Multipole& magnet, const std::string& attribute, const std::string& target,
            double factor) {
        requireRigidity(factor, target);
        int order;
        bool skew;
        if (magnet.getFamily() == Multipole::Family::Quadrupole) {
            if (attribute != "K1" && attribute != "K1S")
                throw OpalException("CATALYST", target + " expects K1 or K1S on a QUADRUPOLE.");
            order = 1;
            skew  = attribute == "K1S";
        } else {
            // OPALX deck arrays are one-based. Entry 1 is the reserved zero dipole.
            if (attribute.size() != 5
                || !(attribute.starts_with("KN[") || attribute.starts_with("KS["))
                || attribute[4] != ']' || attribute[3] < '2' || attribute[3] > '0' + MAX_MP_ORDER)
                throw OpalException(
                        "CATALYST",
                        target + " expects KN[2]..KN[5] or KS[2]..KS[5] on a MULTIPOLE.");
            order = attribute[3] - '1';
            skew  = attribute[1] == 'S';
        }
        const auto [strength, error] = magnet.getComponentStrength(order, skew);
        auto assign                  = [&magnet, order, skew, factor, error](double value) {
            if (skew)
                magnet.setSkewComponent(order, value * factor, error);
            else
                magnet.setNormalComponent(order, value * factor, error);
        };
        return {strength / factor, std::format("m^-{}", order + 1), assign, factor, error};
    }
}  // namespace

opalx::SteeringParameter opalx::bindSteeringParameter(
        ElementBase& element, const std::string& attribute, const std::string& target,
        double factor) {
    if (auto* cavity = dynamic_cast<RFCavity*>(&element)) {
        if (element.getType() != ElementType::RFCAVITY || cavity->hasTimeDependence())
            throw OpalException(
                    "CATALYST", target + " requires a static STANDING or IDEAL RFCAVITY.");
        if (attribute == "LAG")
            return {cavity->getPhasem(), "rad", [cavity](double v) {
                        cavity->setPhasem(v);
                    }};
        if (attribute == "VOLT")
            return {cavity->getAmplitudem(), "MV/m", [cavity](double v) {
                        cavity->setAmplitudem(v);
                    }};
    } else if (auto* bend = dynamic_cast<SBend*>(&element)) {
        return bendParameter(*bend, attribute, target, factor);
    } else if (auto* bend = dynamic_cast<RBend*>(&element)) {
        if (bend->hasFieldMap())
            throw OpalException(
                    "CATALYST", target + " requires an analytic RBEND without a field profile.");
        return bendParameter(*bend, attribute, target, factor);
    } else if (auto* magnet = dynamic_cast<Multipole*>(&element)) {
        return multipoleParameter(*magnet, attribute, target, factor);
    } else if (auto* solenoid = dynamic_cast<Solenoid*>(&element); solenoid && attribute == "KS") {
        return {solenoid->getKS(), "m^-1", [solenoid](double v) {
                    solenoid->setKS(v);
                }};
    } else if (auto* map = dynamic_cast<FieldmapElement*>(&element);
               map && element.getType() == ElementType::FIELDMAP) {
        if (attribute == "ESCALE" && !map->hasElectricField())
            throw OpalException(
                    "CATALYST", target + " requires a map containing an electric field.");
        if (attribute == "BSCALE")
            return {map->getBScale(), "map scale", [map](double v) {
                        map->setBScale(v);
                    }};
        if (attribute == "ESCALE")
            return {map->getEScale(), "map scale", [map](double v) {
                        map->setEScale(v);
                    }};
    }
    throw OpalException(
            "CATALYST",
            "Unsupported steering parameter " + target + " for " + element.getTypeString() + ".");
}
#endif
