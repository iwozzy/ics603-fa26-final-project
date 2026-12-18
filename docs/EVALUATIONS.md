# Datasets

Here are the datasets I've created to evaluate the three functions the app will use the LLM for.

Datasets are located in the `backend/evals/datasets` directory. 

I've evaluated the synthetic cases using my own judgment, by looking through them and assessing their fidelity against my personal data, as well as the public data I was able to find on Reddit (e.g. r/MovieSuggestions) and through Google Images (which led me to Facebook/Instagram/eBay). 

<br>

## Movie title extraction from text notes
  
|Dataset|Purpose|Cases|
|-------|-------|-----|
|movie_search_notes_mix.yaml|A general mix of synthetic & public movie notes|8|
|movie_search_notes_2026.yaml|Synthetic set of notes to check model's ability to recall recent movie titles|3|
|movie_search_notes_misspelled.yaml|Synthetic set of notes to check model's ability to recall misspelled movie titles|2|
|movie_search_notes_full.yaml|Combines all of the above into one dataset|13|
  
 <br>

## Movie title extraction from photos
  
|Dataset|Purpose|Cases|
|-------|-------|-----|
|movies_search_photos_mix.yaml|A general mix of synthetic & public photos of DVDs and movie library screenshots|10|
|movies_search_photos_harry_potter.yaml|A public set of Harry Potter DVD covers to assess the model’s ability to recall similar titles|2|
|movies_search_photos_model_support.yaml|A subset of cases to quickly evaluate model image support|3|

<br>

## Movie recommendations based on the user's following and watchlist
  
|Dataset|Purpose|Cases|
|-------|-------|-----|
|movie_suggestions_mix.yaml|A synthetic set of user preferences to evaluate the model’s alignment|3|

<br>

# Eval harness

To run the experiments I asked Codex to create an evals runner harness where I could specify the models, settings, and the datasets in an experiment file to be easily run without duplicating all the setup code. When an experiment is added it can be run using:

`make run-eval name=evals.experiments.movie_title_text_extraction`

This harness has helped me with running evals, but there are improvements I'd like to make to its architecture.

<br>

# Experiments

## Movie Title Extraction From Notes

### Establish model support & baseline (`movie_title_text_extraction_model_support_tool.py`)

This was the first experiment I ran using the `movie_search_notes_mix.yaml` dataset, to see which of the gateway models supported my configuration.

![alt text](submission/movie_title_text_extraction_tool:movie_search_notes_mix-overview.jpg)
![alt text](submission/movie_title_text_extraction_tool:movie_search_notes_mix-duration.jpg)
![alt text](submission/movie_title_text_extraction_tool:movie_search_notes_mix-cost.jpg)


My goal was to find a good enough title extraction model (80%+), that ran quickly (<3s), and was affordable (<$0.0001). This began to show me some candidates that met or were close to these criteria.


|Model|TitleRecall|Task duration (average)|Cost|
|-----|----------|-----------------------|----|
|gpt-4.1-nano|0.726|1.43s|$0.000077|
|gemma-4-31B-it-jetstream|0.857|2.14s|$0.0000|
|claude-haiku-5.5|0.94|1.48s|$0.000184|
|gpt-oss-120b|0.926|4.97s|$0.0000|



In the run log I also saw the following error:

```
ModelRequestRejectedError: OpenAI rejects tools, output tools included, while reasoning is enabled on 'gpt-6-luna' over Chat Completions. Use `OpenAIResponsesModel`, or disable reasoning with `thinking=False` instead.
```

The investigation showed me that the output mode is something that can be configured and the model can be prompted, or asked to use tools, to produce a structured output. 

### Establish model support & baseline (`movie_title_text_extraction_model_support_prompted.py`)

I then changed the `output_mode` to `prompted` (`PromptedOutput(list[str])`). I wanted to check how the models would handle the extraction task in this mode, and whether I would get reasoning back with `gpt-6-luna`.

![alt text](submission/movie_title_text_extraction_prompted:movie_search_notes_mix-overview.jpg)
![alt text](submission/movie_title_text_extraction_prompted:movie_search_notes_mix-duration.jpg)
![alt text](submission/movie_title_text_extraction_prompted:movie_search_notes_mix-cost.jpg)


This change improved the performance of `gpt-4.1-nano` which was now my front runner because of its speed, but it decreased the performance of others. `gemma-4-31B-it-jetstream` exceeded the maximum number of retries (0) in this mode. Given its recall, speed, and cost, I would switch to it (in tool output mode) once the cost became a limiting factor.

|Model|TitleRecall|Task duration (average)|Cost|
|-----|----------|-----------------------|----|
|gpt-4.1-nano|0.856|1.32s|$0.00007|
|claude-haiku-5.5|0.948|3.05s|$0.000331|
|gpt-oss-120b|0.931|6.11s|$0.0000|


### Evaluate candidate models on larger and more diverse dataset (movie_title_text_extraction_candidates.py)

To make a final decision on the model, I then ran the experiment using my full dataset, which includes the misspelled titles as well as the recently released movies, on the top candidates from the previous two runs.

![alt text](submission/movie_title_text_extraction_candidates:movie_search_notes_full-overview.jpg)
![alt text](submission/movie_title_text_extraction_candidates:movie_search_notes_full-duration.jpg)
![alt text](submission/movie_title_text_extraction_candidates:movie_search_notes_full-cost.jpg)


|Model|Output mode|TitleRecall|Task duration (average)|Cost|
|-----|-----------|----------|-----------------------|----|
|gpt-4.1-nano|Prompted|0.828|1.34s|$0.000068|
|gemma-4-31B-it-jetstream|Tool|0.834|2.06s|$0.0000|
|claude-haiku-5.5|Tool|0.885|1.45s|$0.00018|
|gpt-oss-120b|Tool|0.891|4.93s|$0.0000|


Based on these results I decided to go with `gpt-4.1-nano` for text extraction, as it has a good balance of speed and cost. `claude-haiku-5.5` has better performance, but for a little over 2.5x the cost. `gemma-4-31B-it-jetstream` is actually a really good alternative given how close its performance and speed are, and it's free. Since the model is configurable with an environment variable this is the one I would switch to if needed for cost reasons (though an `output_mode` environment variable would also need to be added to make this possible without a code change, as currently it's hardcoded).

## Movie Title Extraction From Photos

I followed a similar process to the above for deciding the model for movie title extraction from photos. 

I first established model support and baseline (movie_title_photo_extraction_model_support.py) using a smaller dataset (movies_search_photos_model_support.yaml). I then evaluated the candidates (movie_title_photo_extraction.py) using the larger dataset (movies_search_photos_mix.yaml) as well as a potential edge case dataset (movie_title_photo_extraction_harry_potter.py, movies_search_photos_harry_potter.yaml).

I went with `qwen-3.8-27b` for its balance of performance, speed, and cost (free).


## Movie Recommendations / Suggestions

For evaluating movie suggestions I introduced an LLMJudge evaluator to score (pass / fail) the outputs. At first I used `gpt-4.1-nano` as the judge and after reviewing its reasoning quickly decided to try a more capable model (`gpt-6.1-sol`), which produced more accurate judgments.

Here is an example where the `gpt-4.1-nano` reasoning for failing a case was not accurate. None of the movies the model suggested appeared in the user's seen list or watchlist, despite the judge claiming otherwise.

![alt text](submission/movie_suggestions:movie_suggestions_mix-incorrect-judge.jpg)

Here is the rubric I used, configured in the dataset:

```
Evaluate whether the recommendations align with the user's interests
based on the cast and crew they follow, the movies they've seen,
and the movies they've saved to their watchlist.

Require exactly three distinct movie titles. Recommendations should
fit the user's interests while allowing for discovery; they need not
all feature someone the user follows.

Fail if any recommendation is already in the user's seen or watchlist
movies, including an alternate spelling or title of the same movie.
```

### Establish model support & baseline (movie_suggestions.py)

Here I ran the experiment with the dataset (movie_suggestions_mix.yaml) containing example user data that I created myself based on movie themes to help make the judgments more consistent.

![alt text](submission/movie_suggestions:movie_suggestions_mix-overview.jpg)
![alt text](submission/movie_suggestions:movie_suggestions_mix-duration.jpg)
![alt text](submission/movie_suggestions:movie_suggestions_mix-cost.jpg)

Here are my candidates, where I was looking for primarily a balance of alignment (100%), speed (<5s), and cost (<$0.0001). I also decided that a user might be willing to wait for suggestions a little longer than for search results where one is perceived as a qualitative ask and the other is quantitative (even though both use probabilistic methods).

|Model|Suggestion alignment|Task duration (average)|Cost|
|-----|----------|-----------------------|----|
|gpt-4.1-nano|89%|1.66s|$0.000029|
|gpt-6-luna|100%|2.18s|$0.00009|
|claude-haiku-5.5|100%|3.24s|$0.000208|
|gpt-oss-120b|100%|4.24s|$0.0000|
|qwen-3.8-27b|89%|7.18s|$0.0000|


This led me to choose `gpt-oss-120b` because it was fast enough (too fast might be potentially perceived as lower quality in this case) and was free.

### Change prompt: look for themes (movie_suggestions_themes.py)

I also ran the same experiment as above, while slightly changing the prompt to ask the model to look for themes and make suggestions based on those. This didn't have a significant impact on the alignment score and given the pass / fail LLMJudge evaluator it's hard to capture the nuance of those differences.

I was happy with the results I was getting with the original prompt, and didn't think it was worth developing a more qualitative evaluator at this time as those judgments are more subjective in my mind. 

# Other learnings & reflections

I found the process of coming up with datasets, evaluators, and running experiments very satisfying in working with the probabilistic outputs of LLMs. 

In the future I would like to keep a better running log of the experiments I run, along with my analysis of the results. Having the datasets and experiments defined in code and version controlled has been great for repeatability, and logging the learnings / analysis somewhere alongside of them (perhaps in a Jupyter notebook) would add to that rigor.

I would also like to learn how to better name the different parts of experiments so that they're easily navigable in the Logfire Evals interface. At the moment I'm finding it a little challenging to find the experiment I'm looking for, and once I find it, navigating the variants and cases feels like it could be more intuitive with the right naming / categorization according to the available vocabulary (dataset, experiment, run, case).

At the moment my TitleRecall evaluator only does a case-insensitive comparison but this does miss some titles due to model variance in applying punctuation (e.g. hyphens, colons, ampersands, exclamation points which sometimes appear in titles). Also another version of the evaluator could be more permissive in this context (checking closeness rather than an exact match) as the provider (TMDB) search can still return the correct movie.

I also really liked how the LLM-judge was helpful in quickly scoring the model's movie recommendations, where to some extent it's a subjective call and a human review would perhaps be most helpful. I thought it was a great middle ground.