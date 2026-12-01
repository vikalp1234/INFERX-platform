export interface TokenPiece {
  id: number;
  text: string;
}

export interface TokenizeResult {
  tokenCount: number;
  tokens: TokenPiece[];
}
