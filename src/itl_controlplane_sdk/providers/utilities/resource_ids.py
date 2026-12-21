"""
Enhanced resource ID generation with ARM, ARN and URN support for ITL ControlPlane SDK.

Three canonical formats are supported:

ARM (Azure-style):
    /subscriptions/{sub}/resourceGroups/{rg}/providers/{ns}/{type}/{name}

ARN (AWS-style):
    arn:itl:{service}:{region}:{subscription_id}:{resource_type}/{resource_name}
    arn:itl:{service}:{region}:{subscription_id}:resourceGroups/{rg}/{resource_type}/{resource_name}

URN (RFC 8141):
    urn:itl:{provider_namespace}:{subscription_id}:{resource_group}:{resource_type}:{resource_name}
    (resource_group is omitted / replaced by '' when not applicable)
"""
import re
import uuid
from typing import Optional
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_URN_SEP = ":"
_ARN_PREFIX = "arn:itl"


def _arm_path(
    subscription_id: str,
    resource_group: Optional[str],
    provider_namespace: str,
    resource_type: str,
    resource_name: str,
) -> str:
    if resource_group:
        return (
            f"/subscriptions/{subscription_id}"
            f"/resourceGroups/{resource_group}"
            f"/providers/{provider_namespace}/{resource_type}/{resource_name}"
        )
    return (
        f"/subscriptions/{subscription_id}"
        f"/providers/{provider_namespace}/{resource_type}/{resource_name}"
    )


def _arn_string(
    subscription_id: str,
    resource_group: Optional[str],
    provider_namespace: str,
    resource_type: str,
    resource_name: str,
    region: str = "",
) -> str:
    """
    Build an ARN-style identifier.

    Format:
        arn:itl:{service}:{region}:{subscription_id}:{resource_type}/{resource_name}
        arn:itl:{service}:{region}:{subscription_id}:resourceGroups/{rg}/{resource_type}/{resource_name}

    Where {service} is the lower-cased last segment of provider_namespace
    (e.g. ITL.Compute → compute).
    """
    service = provider_namespace.split(".")[-1].lower()
    if resource_group:
        resource_part = f"resourceGroups/{resource_group}/{resource_type}/{resource_name}"
    else:
        resource_part = f"{resource_type}/{resource_name}"
    return f"arn:itl:{service}:{region}:{subscription_id}:{resource_part}"


def _urn_string(
    subscription_id: str,
    resource_group: Optional[str],
    provider_namespace: str,
    resource_type: str,
    resource_name: str,
) -> str:
    """
    Build a URN-style identifier (RFC 8141).

    Format:
        urn:itl:{provider_namespace}:{subscription_id}:{resource_group}:{resource_type}:{resource_name}

    When resource_group is absent an empty segment is used so the URN remains
    parseable by position.
    """
    rg_segment = resource_group or ""
    # Colons inside segments must be percent-encoded per RFC 8141; dots are fine.
    ns_encoded = provider_namespace.replace(":", "%3A")
    return (
        f"urn:itl:{ns_encoded}"
        f":{subscription_id}"
        f":{rg_segment}"
        f":{resource_type}"
        f":{resource_name}"
    )


# ---------------------------------------------------------------------------
# ResourceIdentity
# ---------------------------------------------------------------------------


class ResourceIdentity(BaseModel):
    """Resource identity expressed in ARM, ARN and URN formats."""

    resource_id: str = Field(..., description="Hierarchical path-based ID (ARM-style)")
    resource_guid: str = Field(..., description="Globally unique identifier (GUID)")
    arn: str = Field(..., description="ARN-style identifier (AWS convention)")
    urn: str = Field(..., description="URN identifier (RFC 8141)")

    @classmethod
    def create(
        cls,
        subscription_id: str,
        resource_group: Optional[str],
        provider_namespace: str,
        resource_type: str,
        resource_name: str,
        guid: Optional[str] = None,
        region: str = "",
    ) -> "ResourceIdentity":
        """Create a resource identity in all three canonical formats."""
        if guid is None:
            guid = str(uuid.uuid4())

        return cls(
            resource_id=_arm_path(
                subscription_id, resource_group, provider_namespace, resource_type, resource_name
            ),
            resource_guid=guid,
            arn=_arn_string(
                subscription_id, resource_group, provider_namespace, resource_type, resource_name, region
            ),
            urn=_urn_string(
                subscription_id, resource_group, provider_namespace, resource_type, resource_name
            ),
        )


# ---------------------------------------------------------------------------
# generate_resource_id  (ARM, backward-compatible)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# ResourceIdParser  — unified builder + parser for all three formats
# ---------------------------------------------------------------------------


class ResourceIdParser:
    """
    Utility class for building and parsing ITL resource identifiers.

    All methods are static; the class is never instantiated.

    Formats
    -------
    ARM  ``/subscriptions/{sub}/resourceGroups/{rg}/providers/{ns}/{type}/{name}``
    ARN  ``arn:itl:{service}:{region}:{sub}:resourceGroups/{rg}/{type}/{name}``
    URN  ``urn:itl:{ns}:{sub}:{rg}:{type}:{name}``
    """

    # ------------------------------------------------------------------
    # Builders
    # ------------------------------------------------------------------

    @staticmethod
    def build_arm(
        subscription_id: str,
        resource_group: Optional[str],
        provider_namespace: str,
        resource_type: str,
        resource_name: str,
        include_guid: bool = False,
        guid: Optional[str] = None,
    ) -> str:
        """
        Build an ARM-style resource ID.

        Examples::

            ResourceIdParser.build_arm("sub-123", "rg-test", "ITL.Compute", "virtualMachines", "vm-1")
            # → "/subscriptions/sub-123/resourceGroups/rg-test/providers/ITL.Compute/virtualMachines/vm-1"

            ResourceIdParser.build_arm(..., include_guid=True)
            # → "/subscriptions/.../vm-1?guid=<freshly generated uuid4>"

            ResourceIdParser.build_arm(..., include_guid=True, guid=identity.resource_guid)
            # → "/subscriptions/.../vm-1?guid=<identity.resource_guid>" — embeds that exact GUID
            #   instead of generating an unrelated one, so it matches a ResourceIdentity
            #   built for the same resource.
        """
        base = _arm_path(subscription_id, resource_group, provider_namespace, resource_type, resource_name)
        if not include_guid:
            return base
        return f"{base}?guid={guid or uuid.uuid4()}"

    @staticmethod
    def build_arn(
        subscription_id: str,
        resource_group: Optional[str],
        provider_namespace: str,
        resource_type: str,
        resource_name: str,
        region: str = "",
    ) -> str:
        """
        Build an ARN-style resource identifier.

        Examples::

            ResourceIdParser.build_arn("sub-123", "rg-test", "ITL.Compute", "virtualMachines", "vm-1", "westeurope")
            # → "arn:itl:compute:westeurope:sub-123:resourceGroups/rg-test/virtualMachines/vm-1"
        """
        return _arn_string(subscription_id, resource_group, provider_namespace, resource_type, resource_name, region)

    @staticmethod
    def build_urn(
        subscription_id: str,
        resource_group: Optional[str],
        provider_namespace: str,
        resource_type: str,
        resource_name: str,
    ) -> str:
        """
        Build a URN-style resource identifier (RFC 8141).

        Examples::

            ResourceIdParser.build_urn("sub-123", "rg-test", "ITL.Compute", "virtualMachines", "vm-1")
            # → "urn:itl:ITL.Compute:sub-123:rg-test:virtualMachines:vm-1"
        """
        return _urn_string(subscription_id, resource_group, provider_namespace, resource_type, resource_name)

    # ------------------------------------------------------------------
    # Parsers
    # ------------------------------------------------------------------

    @staticmethod
    def parse_arm(resource_id: str) -> dict:
        """
        Parse an ARM-style resource ID into its components.

        Returns a dict with keys:
            ``subscription_id``, ``resource_group``, ``provider_namespace``,
            ``resource_type``, ``resource_name``, ``guid``
        """
        parts: dict = {}

        if "?guid=" in resource_id:
            base_id, guid_part = resource_id.split("?guid=", 1)
            parts["guid"] = guid_part
        else:
            base_id = resource_id
            parts["guid"] = None

        segments = base_id.strip("/").split("/")

        if len(segments) >= 2 and segments[0] == "subscriptions":
            parts["subscription_id"] = segments[1]

            if len(segments) >= 4 and segments[2] == "resourceGroups":
                parts["resource_group"] = segments[3]
                if len(segments) >= 7 and segments[4] == "providers":
                    parts["provider_namespace"] = segments[5]
                    parts["resource_type"] = segments[6]
                    if len(segments) >= 8:
                        parts["resource_name"] = segments[7]
            elif len(segments) >= 5 and segments[2] == "providers":
                parts["resource_group"] = None
                parts["provider_namespace"] = segments[3]
                parts["resource_type"] = segments[4]
                if len(segments) >= 6:
                    parts["resource_name"] = segments[5]

        return parts

    @staticmethod
    def parse_arn(arn: str) -> dict:
        """
        Parse an ITL ARN-style identifier into its components.

        Supported formats::

            arn:itl:{service}:{region}:{subscription_id}:{resource_type}/{resource_name}
            arn:itl:{service}:{region}:{subscription_id}:resourceGroups/{rg}/{resource_type}/{resource_name}

        Returns a dict with keys:
            ``partition``, ``service``, ``region``, ``subscription_id``,
            ``resource_group``, ``resource_type``, ``resource_name``
        """
        if not arn.startswith("arn:"):
            raise ValueError(f"Not a valid ARN: {arn!r}")

        _prefix, partition, service, region, subscription_id, *resource_parts = arn.split(":", 5)
        resource_str = resource_parts[0] if resource_parts else ""

        result: dict = {
            "partition": partition,
            "service": service,
            "region": region,
            "subscription_id": subscription_id,
            "resource_group": None,
            "resource_type": None,
            "resource_name": None,
        }

        rg_match = re.match(r"resourceGroups/([^/]+)/([^/]+)/(.+)", resource_str)
        if rg_match:
            result["resource_group"] = rg_match.group(1)
            result["resource_type"] = rg_match.group(2)
            result["resource_name"] = rg_match.group(3)
            return result

        plain_match = re.match(r"([^/]+)/(.+)", resource_str)
        if plain_match:
            result["resource_type"] = plain_match.group(1)
            result["resource_name"] = plain_match.group(2)

        return result

    @staticmethod
    def parse_urn(urn: str) -> dict:
        """
        Parse an ITL URN-style identifier into its components.

        Format::

            urn:itl:{provider_namespace}:{subscription_id}:{resource_group}:{resource_type}:{resource_name}

        ``resource_group`` may be an empty string when not applicable.

        Returns a dict with keys:
            ``provider_namespace``, ``subscription_id``, ``resource_group``,
            ``resource_type``, ``resource_name``
        """
        if not urn.lower().startswith("urn:itl:"):
            raise ValueError(f"Not a valid ITL URN: {urn!r}")

        segments = urn.split(":", 6)
        if len(segments) < 7:
            raise ValueError(f"Malformed ITL URN — expected 7 colon-separated segments: {urn!r}")

        _, _, ns_encoded, subscription_id, resource_group, resource_type, resource_name = segments

        return {
            "provider_namespace": ns_encoded.replace("%3A", ":"),
            "subscription_id": subscription_id,
            "resource_group": resource_group or None,
            "resource_type": resource_type,
            "resource_name": resource_name,
        }

    # ------------------------------------------------------------------
    # Auto-detect
    # ------------------------------------------------------------------

    @staticmethod
    def parse(resource_id: str) -> dict:
        """
        Detect the format and parse any ITL resource ID.

        Dispatches to :meth:`parse_arm`, :meth:`parse_arn`, or :meth:`parse_urn`
        based on the string prefix.

        Raises ``ValueError`` if the format cannot be detected.
        """
        if resource_id.startswith("arn:"):
            return ResourceIdParser.parse_arn(resource_id)
        if resource_id.lower().startswith("urn:"):
            return ResourceIdParser.parse_urn(resource_id)
        if resource_id.startswith("/subscriptions/"):
            return ResourceIdParser.parse_arm(resource_id)
        raise ValueError(f"Unrecognised resource ID format: {resource_id!r}")


# ---------------------------------------------------------------------------
# Module-level aliases  (backward-compatible shims)
# ---------------------------------------------------------------------------

def generate_resource_id(
    subscription_id: str,
    resource_group: Optional[str],
    provider_namespace: str,
    resource_type: str,
    resource_name: str,
    include_guid: bool = False,
    guid: Optional[str] = None,
) -> str:
    return ResourceIdParser.build_arm(
        subscription_id, resource_group, provider_namespace, resource_type, resource_name, include_guid, guid
    )


def parse_resource_id(resource_id: str) -> dict:
    return ResourceIdParser.parse_arm(resource_id)


def parse_arn(arn: str) -> dict:
    return ResourceIdParser.parse_arn(arn)


def parse_urn(urn: str) -> dict:
    return ResourceIdParser.parse_urn(urn)


# ---------------------------------------------------------------------------
# Example / smoke test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    identity = ResourceIdentity.create(
        subscription_id="sub-123",
        resource_group="rg-test",
        provider_namespace="ITL.Compute",
        resource_type="virtualMachines",
        resource_name="vm-1",
        region="westeurope",
    )
    print("ARM :", identity.resource_id)
    print("ARN :", identity.arn)
    print("URN :", identity.urn)
    print("GUID:", identity.resource_guid)

    print("\n--- round-trip ---")
    print("parse_resource_id:", parse_resource_id(identity.resource_id))
    print("parse_arn        :", parse_arn(identity.arn))
    print("parse_urn        :", parse_urn(identity.urn))
