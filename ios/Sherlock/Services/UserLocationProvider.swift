import Combine
import CoreLocation
import Foundation

/// One-shot device location provider for centering the crime & 911 map on the user.
/// Updates are delivered on the main thread (CLLocationManager was created there).
final class UserLocationProvider: NSObject, ObservableObject, CLLocationManagerDelegate {
    @Published private(set) var location: CLLocation?
    @Published private(set) var authorizationStatus: CLAuthorizationStatus = .notDetermined
    @Published private(set) var errorMessage: String?

    private let manager = CLLocationManager()

    override init() {
        super.init()
        authorizationStatus = manager.authorizationStatus
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
        manager.distanceFilter = 25
    }

    var isAuthorized: Bool {
        authorizationStatus == .authorizedWhenInUse || authorizationStatus == .authorizedAlways
    }

    /// Requests when-in-use permission if needed, then asks for the current location.
    func requestLocation() {
        errorMessage = nil
        switch manager.authorizationStatus {
        case .notDetermined:
            manager.requestWhenInUseAuthorization()
        case .authorizedWhenInUse, .authorizedAlways:
            manager.requestLocation()
        case .denied, .restricted:
            errorMessage = "Location access is off for Sherlock. Enable it in Settings › Privacy & Security › Location Services to center the map on you — or keep using the approximate IP-based location."
        @unknown default:
            errorMessage = "Location access is not available on this device."
        }
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        authorizationStatus = manager.authorizationStatus
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways:
            errorMessage = nil
            manager.requestLocation()
        case .denied, .restricted:
            errorMessage = "Location access is off for Sherlock. Enable it in Settings › Privacy & Security › Location Services to center the map on you — or keep using the approximate IP-based location."
        default:
            break
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let loc = locations.last, loc.horizontalAccuracy >= 0 else { return }
        location = loc
        errorMessage = nil
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if let cl = error as? CLError {
            switch cl.code {
            case .denied:
                errorMessage = "Location access was denied. Enable Location Services for Sherlock in Settings to use your device location on the map."
            case .locationUnknown:
                errorMessage = "Your location is not available yet — move somewhere with a clearer signal and try again."
            case .network:
                errorMessage = "Location is unavailable right now (network error). Check your connection and try again."
            default:
                errorMessage = "Couldn't get your location: \\(error.localizedDescription)"
            }
        } else {
            errorMessage = "Couldn't get your location: \\(error.localizedDescription)"
        }
    }
}
