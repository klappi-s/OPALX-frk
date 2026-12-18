#ifndef OPALX_STEERING_PARAMETER_H
#define OPALX_STEERING_PARAMETER_H

#include <cmath>
#include <functional>
#include <string>

class ElementBase;

namespace opalx {
    /// One writable physical occurrence. Values on the Live interface use deck units.
    struct SteeringParameter {
        double initial;
        std::string unit;
        std::function<void(double)> assign;
        // Validate the conversion to a physical field before committing a group edit.
        double fieldFactor = 1.0;
        double fieldError  = 0.0;

        bool accepts(double value) const {
            const double field = value * fieldFactor;
            return std::isfinite(value) && std::isfinite(field)
                   && std::isfinite(field + fieldError);
        }
    };

    SteeringParameter bindSteeringParameter(
            ElementBase& element, const std::string& attribute, const std::string& target,
            double momentumScale);
}  // namespace opalx
#endif
