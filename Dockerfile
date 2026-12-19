FROM public.ecr.aws/lambda/python:3.12
ENV PYTHONDONTWRITEBYTECODE=1
COPY backend/requirements-lambda.txt /tmp/
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements-lambda.txt && python -m pip check
COPY backend/app/ ${LAMBDA_TASK_ROOT}/app/
CMD ["app.lambda_handler.handler"]
