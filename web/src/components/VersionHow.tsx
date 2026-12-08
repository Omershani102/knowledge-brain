// How a version was made, in words (U-19): on the article page (its last change and its list) and a version's page.
import { Link } from "react-router-dom";
import type { VersionHowFields } from "../api";

export default function VersionHow({ v }: { v: VersionHowFields }) {
  const when = new Date(v.created_at).toLocaleString();
  if (v.source === "seed") return <>loaded from the help center on {when}</>;
  if (v.source === "proposal") {
    return (
      <>
        proposal from <Link to={`/changes/${v.change_id}#proposal-${v.proposal_id}`}>{v.change_id}</Link> accepted by {v.created_by} on {when}
      </>
    );
  }
  return <>edited by hand by {v.created_by} on {when}</>;
}
