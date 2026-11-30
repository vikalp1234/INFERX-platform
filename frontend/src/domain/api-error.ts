/** An API failure. `code` is the backend envelope code, or one of the client-side codes
 * `network_error`, `unexpected_response`, `demo_mode`. `requestId` is null when unknown. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string | null;

  constructor(code: string, message: string, status: number, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}
