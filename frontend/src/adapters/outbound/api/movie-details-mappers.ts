import * as z from 'zod';
import type { MovieDetails } from '../../../domain/movie-details';
import { zMovieCreditResponse, zMovieDetailsResponse } from './generated/zod.gen';

// Requested with include=credits, so credits must be present.
const detailsWithCredits = zMovieDetailsResponse.extend({ credits: z.array(zMovieCreditResponse) });

export function mapMovieDetails(value: unknown): MovieDetails {
  const dto = detailsWithCredits.parse(value);
  return {
    id: dto.id, title: dto.title, overview: dto.overview, posterImageUrl: dto.poster_image_url, releaseDate: dto.release_date,
    credits: dto.credits.map(credit => ({
      ...(credit.id === null ? {} : { id: credit.id }), provider: credit.provider, providerId: credit.provider_id, name: credit.name, profileImageUrl: credit.profile_image_url, creditType: credit.credit_type,
      character: credit.credit_character, order: credit.credit_order, department: credit.credit_department, job: credit.credit_job,
    })),
  };
}
