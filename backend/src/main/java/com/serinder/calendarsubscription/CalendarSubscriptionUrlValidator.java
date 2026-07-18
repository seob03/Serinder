package com.serinder.calendarsubscription;

import com.serinder.common.RequestValidationException;
import java.net.Inet4Address;
import java.net.Inet6Address;
import java.net.InetAddress;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.UnknownHostException;
import org.springframework.stereotype.Component;

@Component
class CalendarSubscriptionUrlValidator {
    URI validate(String rawUrl) {
        URI uri;
        try {
            uri = new URI(rawUrl == null ? "" : rawUrl.trim());
        } catch (URISyntaxException exception) {
            throw invalid();
        }
        if (!"https".equalsIgnoreCase(uri.getScheme())
                || uri.getHost() == null
                || uri.getHost().isBlank()
                || uri.getRawFragment() != null) {
            throw invalid();
        }

        InetAddress[] addresses;
        try {
            addresses = InetAddress.getAllByName(uri.getHost());
        } catch (UnknownHostException exception) {
            throw new RequestValidationException(
                    "CALENDAR_SUBSCRIPTION_URL_UNRESOLVABLE", "Calendar subscription host could not be resolved");
        }
        if (addresses.length == 0) {
            throw unsafe();
        }
        for (InetAddress address : addresses) {
            if (!isPublic(address)) {
                throw unsafe();
            }
        }
        return uri;
    }

    private boolean isPublic(InetAddress address) {
        if (address.isAnyLocalAddress()
                || address.isLoopbackAddress()
                || address.isLinkLocalAddress()
                || address.isSiteLocalAddress()
                || address.isMulticastAddress()) {
            return false;
        }
        byte[] bytes = address.getAddress();
        if (address instanceof Inet4Address) {
            int first = Byte.toUnsignedInt(bytes[0]);
            int second = Byte.toUnsignedInt(bytes[1]);
            return first != 0
                    && first != 127
                    && !(first == 100 && second >= 64 && second <= 127)
                    && !(first == 169 && second == 254)
                    && first < 224;
        }
        if (address instanceof Inet6Address) {
            int first = Byte.toUnsignedInt(bytes[0]);
            return (first & 0xfe) != 0xfc;
        }
        return false;
    }

    private RequestValidationException invalid() {
        return new RequestValidationException(
                "CALENDAR_SUBSCRIPTION_URL_INVALID", "Calendar subscription URL must be a valid HTTPS URL");
    }

    private RequestValidationException unsafe() {
        return new RequestValidationException(
                "CALENDAR_SUBSCRIPTION_URL_UNSAFE", "Calendar subscription URL must use a public host");
    }
}
