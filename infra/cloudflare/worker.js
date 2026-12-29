// jury.football -> the CloudFront site. Cloudflare serves jury.football (its own HTTPS
// certificate) and fetches each request from CloudFront under CloudFront's own name, so
// AWS needs no certificate: the AWS Projects account's managed SCP blocks the KMS calls
// ACM makes, and lifting it means giving up the account's spend limit (infra/README.md).
const ORIGIN = "https://d3saew43kk3ytz.cloudfront.net";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (url.hostname === "www.jury.football") { // one address: www -> the bare domain
      url.hostname = "jury.football";
      return Response.redirect(url.toString(), 301);
    }
    return fetch(new URL(url.pathname + url.search, ORIGIN), request);
  },
};
