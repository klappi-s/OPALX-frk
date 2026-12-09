#include "Algorithms/SteeringParameter.h"

#include <format>
#include <memory>
#include <vector>
#include "AbsBeamline/FieldmapElement.h"
#include "AbsBeamline/RBend.h"
#include "AbsBeamline/RFCavity.h"
#include "AbsBeamline/SBend.h"
#include "BeamlineCore/MultipoleRep.h"
#include "BeamlineCore/SolenoidRep.h"
#include "Channels/Channel.h"
#include "Utilities/OpalException.h"

namespace {
    using opalx::SteeringParameter;

    SteeringParameter channelParameter(
            ElementBase& element, const std::string& channelName, const std::string& unit,
            const std::string& target) {
        std::shared_ptr<Channel> channel(element.getChannel(channelName));
        double value;
        if (!channel || !channel->isSettable() || !channel->get(value))
            throw OpalException("CATALYST", "No writable channel for " + target);
        return {value, unit, [channel](double v) {
                    channel->set(v);
                }};
    }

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
            MultipoleRep& magnet, const std::string& attribute, const std::string& target,
            double factor) {
        requireRigidity(factor, target);
        int order;
        bool skew;
        if (magnet.getFamily() == MultipoleRep::Family::Quadrupole) {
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
        if (element.getType() != ElementType::RFCAVITY
            || cavity->getCavityType() == CavityType::SGSW
            || !cavity->getAmplitudeModelName().empty() || !cavity->getPhaseModelName().empty()
            || !cavity->getFrequencyModelName().empty())
            throw OpalException(
                    "CATALYST", target + " requires a static STANDING or IDEAL RFCAVITY.");
        if (attribute == "LAG") return channelParameter(element, "PHASE", "rad", target);
        if (attribute == "VOLT") return channelParameter(element, "AMPLITUDE", "MV/m", target);
    } else if (auto* bend = dynamic_cast<SBend*>(&element)) {
        return bendParameter(*bend, attribute, target, factor);
    } else if (auto* bend = dynamic_cast<RBend*>(&element)) {
        if (bend->hasFieldMap())
            throw OpalException(
                    "CATALYST", target + " requires an analytic RBEND without a field profile.");
        return bendParameter(*bend, attribute, target, factor);
    } else if (auto* magnet = dynamic_cast<MultipoleRep*>(&element)) {
        return multipoleParameter(*magnet, attribute, target, factor);
    } else if (
            auto* solenoid = dynamic_cast<SolenoidRep*>(&element); solenoid && attribute == "KS") {
        return {solenoid->getKS(), "m^-1",
                [solenoid, factor](double value) {
                    solenoid->setKS(value);
                    solenoid->setBz(value * factor);
                },
                factor};
    } else if (auto* map = dynamic_cast<FieldmapElement*>(&element)) {
        if (attribute == "ESCALE" && !map->hasElectricField())
            throw OpalException(
                    "CATALYST", target + " requires a map containing an electric field.");
        if (attribute == "BSCALE" || attribute == "ESCALE")
            return channelParameter(element, attribute, "map scale", target);
    }
    throw OpalException(
            "CATALYST",
            "Unsupported steering parameter " + target + " for " + element.getTypeString() + ".");
}
